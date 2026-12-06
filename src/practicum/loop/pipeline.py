"""Offline-first orchestration for the post-training improvement loop."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from practicum.errors import LoopContaminationError
from practicum.evidence import load_evidence_bundle, write_json
from practicum.hashing import canonical_json, hash_directory, sha256_file
from practicum.loop.mocks import (
    MockEvalBackend,
    MockServingBackend,
    MockTrainingBackend,
)
from practicum.loop.ports import (
    CheckpointRef,
    EvalBackend,
    EvalReport,
    ServingBackend,
    TrainingBackend,
)
from practicum.loop.spine import (
    CHECKPOINT_SCHEMA_VERSION,
    DATASET_SCHEMA_VERSION,
    EVAL_REPORT_SCHEMA_VERSION,
    FAILURE_COLLECTION_SCHEMA_VERSION,
    LOOP_EVIDENCE_SCHEMA_VERSION,
    DatasetProvenance,
    EvalProvenance,
    FailureRecord,
    SolverTrace,
    TrainingExample,
    canonical_digest,
)
from practicum.runner import discover_tasks
from practicum.task import load_task


@dataclass(frozen=True)
class CollectedLoopInputs:
    positive_traces: tuple[SolverTrace, ...]
    failure_records: tuple[FailureRecord, ...]


@dataclass(frozen=True)
class DatasetBuild:
    path: Path
    provenance: DatasetProvenance
    examples: tuple[TrainingExample, ...]


@dataclass(frozen=True)
class TrainingLoopResult:
    decision: str
    dataset_path: Path
    evidence_path: Path
    dataset_provenance: DatasetProvenance
    eval_provenance: EvalProvenance
    checkpoint: CheckpointRef
    eval_report: EvalReport
    endpoint: str | None
    evidence_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "dataset_path": str(self.dataset_path),
            "evidence_path": str(self.evidence_path),
            "dataset_digest": self.dataset_provenance.dataset_digest,
            "eval_suite_digest": self.eval_provenance.suite_digest,
            "checkpoint_digest": self.checkpoint.digest,
            "eval_report_digest": self.eval_report.report_digest,
            "endpoint": self.endpoint,
            "evidence_digest": self.evidence_digest,
        }


def classify_failure_iteration(iteration: Mapping[str, Any]) -> tuple[str, ...]:
    """Assign the v1 failure taxonomy to one evidence iteration."""

    if iteration.get("apply_status") == "rejected":
        return ("unsafe_patch",)
    if iteration.get("apply_status") == "error":
        return ("patch_apply_error",)
    if iteration.get("proposal_error"):
        return ("provider_error",)
    verification = iteration.get("verification")
    if not isinstance(verification, Mapping):
        return ("no_candidate",)
    if verification.get("completed") is not True:
        return ("verifier_incomplete",)
    if verification.get("passed_checks", 0) == 0:
        return ("zero_pass_verification",)
    return ("partial_repair",)


def _trace_from_iteration(
    *,
    task_id: str,
    prompt: str,
    iteration: Mapping[str, Any],
    evidence_digest: str,
) -> SolverTrace:
    verification = iteration.get("verification")
    verification_passed = isinstance(verification, Mapping) and verification.get("passed") is True
    completion = iteration.get("patch_unified_diff")
    if completion is None:
        completion = ""
    if not isinstance(completion, str):
        raise TypeError("evidence iteration patch_unified_diff must be a string when present")
    metadata = {
        "iteration": iteration.get("iteration"),
        "apply_status": iteration.get("apply_status"),
        "patch_sha256": iteration.get("patch_sha256"),
    }
    if isinstance(verification, Mapping):
        metadata["verification_score"] = verification.get("score")
    return SolverTrace(
        task_id=task_id,
        prompt=prompt,
        completion=completion,
        verification_passed=verification_passed,
        evidence_digest=evidence_digest,
        metadata=metadata,
    )


def _solver_prompt(task_spec: Mapping[str, Any]) -> str:
    """Reconstruct the provider-visible task view embedded in evidence.

    Evidence intentionally embeds the author/verifier spec for replay.  Training
    prompts must not inherit that oracle surface, so this rebuilds only the
    fields present in ``SolverTask.to_dict()``.
    """

    input_section = task_spec.get("input")
    solver_section = task_spec.get("solver")
    if not isinstance(input_section, Mapping) or not isinstance(input_section.get("files"), list):
        raise TypeError("evidence task.spec input.files must be a list")
    if not isinstance(solver_section, Mapping):
        raise TypeError("evidence task.spec solver must be a mapping")
    solver_view = {
        "task_id": task_spec.get("id"),
        "kind": task_spec.get("kind"),
        "title": task_spec.get("title"),
        "summary": task_spec.get("summary"),
        "input_files": list(input_section["files"]),
        "goal": task_spec.get("goal"),
        "max_iterations": solver_section.get("max_iterations"),
    }
    return canonical_json(solver_view, pretty=False)


def _collect_from_evidence(evidence: Mapping[str, Any], *, evidence_digest: str) -> CollectedLoopInputs:
    task = evidence.get("task")
    if not isinstance(task, Mapping) or not isinstance(task.get("id"), str) or not task["id"].strip():
        raise ValueError("evidence task.id must be a non-empty string")
    task_spec = task.get("spec")
    if not isinstance(task_spec, Mapping):
        raise TypeError("evidence task.spec must be a mapping")
    iterations = evidence.get("iterations")
    if not isinstance(iterations, list):
        raise TypeError("evidence iterations must be a list")

    prompt = _solver_prompt(task_spec)
    traces: list[SolverTrace] = []
    failure_records: list[FailureRecord] = []
    for raw_iteration in iterations:
        if not isinstance(raw_iteration, Mapping):
            raise TypeError("evidence iteration entries must be mappings")
        traces.append(
            _trace_from_iteration(
                task_id=task["id"],
                prompt=prompt,
                iteration=raw_iteration,
                evidence_digest=evidence_digest,
            )
        )

    for index, trace in enumerate(traces):
        if trace.verification_passed:
            continue
        correction = next(
            (
                later
                for later in traces[index + 1 :]
                if later.verification_passed and later.completion.strip()
            ),
            None,
        )
        failure_records.append(
            FailureRecord(
                failure=trace,
                taxonomy=classify_failure_iteration(iterations[index]),
                correction=correction,
            )
        )

    positive_traces = tuple(trace for trace in traces if trace.verification_passed and trace.completion.strip())
    return CollectedLoopInputs(positive_traces=positive_traces, failure_records=tuple(failure_records))


def collect_loop_inputs(evidence_paths: Sequence[str | Path]) -> CollectedLoopInputs:
    """Collect verifier-passed traces and classified failures from evidence bundles."""

    if not evidence_paths:
        raise ValueError("evidence_paths must not be empty")
    positive_by_digest: dict[str, SolverTrace] = {}
    failures_by_digest: dict[str, FailureRecord] = {}
    for reference in sorted((Path(path) for path in evidence_paths), key=lambda path: str(path)):
        _bundle_dir, evidence = load_evidence_bundle(reference)
        evidence_digest = canonical_digest(evidence)
        collected = _collect_from_evidence(evidence, evidence_digest=evidence_digest)
        for trace in collected.positive_traces:
            positive_by_digest.setdefault(trace.digest, trace)
        for record in collected.failure_records:
            failures_by_digest.setdefault(record.digest, record)

    return CollectedLoopInputs(
        positive_traces=tuple(positive_by_digest[key] for key in sorted(positive_by_digest)),
        failure_records=tuple(failures_by_digest[key] for key in sorted(failures_by_digest)),
    )


def write_failure_collection(records: Sequence[FailureRecord], output_path: str | Path) -> Path:
    """Write classified failure records as an inspectable loop artifact."""

    path = Path(output_path)
    ordered = sorted((record.to_dict() for record in records), key=lambda item: item["record_digest"])
    write_json(
        path,
        {
            "schema_version": FAILURE_COLLECTION_SCHEMA_VERSION,
            "failure_count": len(ordered),
            "failures": ordered,
        },
    )
    return path


def _positive_example(trace: SolverTrace) -> TrainingExample:
    return TrainingExample(
        task_id=trace.task_id,
        kind="positive",
        prompt=trace.prompt,
        chosen=trace.completion,
        rejected=None,
        source_trace_digests=(trace.digest,),
        metadata={"evidence_digest": trace.evidence_digest},
    )


def _correction_example(record: FailureRecord) -> TrainingExample | None:
    if record.correction is None:
        return None
    if not record.failure.completion.strip() or not record.correction.completion.strip():
        return None
    return TrainingExample(
        task_id=record.task_id,
        kind="correction",
        prompt=record.correction.prompt,
        chosen=record.correction.completion,
        rejected=record.failure.completion,
        source_trace_digests=(record.failure.digest, record.correction.digest),
        metadata={
            "taxonomy": sorted(record.taxonomy),
            "evidence_digest": record.failure.evidence_digest,
        },
    )


def build_post_training_dataset(
    positive_traces: Sequence[SolverTrace],
    failure_records: Sequence[FailureRecord],
    output_path: str | Path,
) -> DatasetBuild:
    """Build the verification-filtered SFT/preference dataset artifact."""

    examples: list[TrainingExample] = []
    skipped_corrections = 0
    for trace in positive_traces:
        if trace.completion.strip():
            examples.append(_positive_example(trace))
    for record in failure_records:
        example = _correction_example(record)
        if example is None:
            skipped_corrections += 1
        else:
            examples.append(example)

    unique_examples: dict[str, TrainingExample] = {}
    duplicate_count = 0
    for example in examples:
        if example.digest in unique_examples:
            duplicate_count += 1
        else:
            unique_examples[example.digest] = example
    ordered_examples = tuple(
        unique_examples[key]
        for key in sorted(unique_examples, key=lambda digest: (unique_examples[digest].task_id, unique_examples[digest].kind, digest))
    )
    if not ordered_examples:
        raise ValueError("no trainable examples remain after verification filtering")

    positive_count = sum(1 for example in ordered_examples if example.kind == "positive")
    correction_count = sum(1 for example in ordered_examples if example.kind == "correction")
    train_task_ids = tuple(sorted({example.task_id for example in ordered_examples}))
    source_trace_digests = tuple(
        sorted({digest for example in ordered_examples for digest in example.source_trace_digests})
    )
    source_evidence_digests = tuple(
        sorted(
            {
                trace.evidence_digest
                for trace in positive_traces
            }
            | {
                record.failure.evidence_digest
                for record in failure_records
            }
            | {
                record.correction.evidence_digest
                for record in failure_records
                if record.correction is not None
            }
        )
    )

    provenance_without_digest = {
        "train_task_ids": list(train_task_ids),
        "example_count": len(ordered_examples),
        "positive_count": positive_count,
        "correction_count": correction_count,
        "duplicate_count": duplicate_count,
        "skipped_correction_count": skipped_corrections,
        "source_trace_digests": list(source_trace_digests),
        "source_evidence_digests": list(source_evidence_digests),
    }
    path = Path(output_path)
    write_json(
        path,
        {
            "schema_version": DATASET_SCHEMA_VERSION,
            "provenance": provenance_without_digest,
            "examples": [example.to_dict() for example in ordered_examples],
        },
    )
    dataset_digest = sha256_file(path)
    provenance = DatasetProvenance(
        dataset_digest=dataset_digest,
        train_task_ids=train_task_ids,
        example_count=len(ordered_examples),
        positive_count=positive_count,
        correction_count=correction_count,
        duplicate_count=duplicate_count,
        skipped_correction_count=skipped_corrections,
        source_trace_digests=source_trace_digests,
        source_evidence_digests=source_evidence_digests,
    )
    return DatasetBuild(path=path, provenance=provenance, examples=ordered_examples)


def eval_provenance_for_suite(golden_suite_path: str | Path) -> EvalProvenance:
    """Hash a golden suite and its task ids for train/eval separation checks."""

    root = Path(golden_suite_path)
    if not root.is_dir():
        raise ValueError(f"golden suite path {root} is not a directory")
    task_ids = tuple(sorted(load_task(task_dir).task_id for task_dir in discover_tasks(root)))
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("golden suite contains duplicate task ids")
    suite_digest, _manifest = hash_directory(root)
    return EvalProvenance(suite_digest=suite_digest, task_ids=task_ids)


def assert_train_eval_disjoint(dataset: DatasetProvenance, evaluation: EvalProvenance) -> None:
    overlap = sorted(set(dataset.train_task_ids) & set(evaluation.task_ids))
    if overlap:
        raise LoopContaminationError(
            "train/eval overlap detected at task granularity: " + ", ".join(overlap)
        )


def _validate_gate_inputs(baseline_scores: Mapping[str, float], min_improvement: float) -> float:
    if not isinstance(baseline_scores, Mapping):
        raise TypeError("baseline_scores must be a mapping")
    baseline = baseline_scores.get("pass_at_k")
    if isinstance(baseline, bool) or not isinstance(baseline, (int, float)) or not math.isfinite(baseline):
        raise ValueError("baseline_scores.pass_at_k must be a finite number")
    if not 0.0 <= float(baseline) <= 1.0:
        raise ValueError("baseline_scores.pass_at_k must be in [0, 1]")
    if isinstance(min_improvement, bool) or not isinstance(min_improvement, (int, float)) or not math.isfinite(min_improvement):
        raise ValueError("min_improvement must be a finite number")
    if min_improvement < 0:
        raise ValueError("min_improvement must be non-negative")
    return float(baseline)


def _checkpoint_payload(checkpoint: CheckpointRef) -> dict[str, Any]:
    return {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "checkpoint": {
            "uri": checkpoint.uri,
            "digest": checkpoint.digest,
            "base_model": checkpoint.base_model,
            "dataset_digest": checkpoint.dataset_digest,
        },
    }


def _report_dict(report: EvalReport) -> dict[str, Any]:
    return {
        "suite": report.suite,
        "scores": dict(report.scores),
        "passed": report.passed,
        "sample_count": report.sample_count,
        "report_digest": report.report_digest,
        "details": dict(report.details),
    }


def _eval_report_payload(report: EvalReport) -> dict[str, Any]:
    return {
        "schema_version": EVAL_REPORT_SCHEMA_VERSION,
        "report": _report_dict(report),
    }


def _artifact_entry(path: Path) -> dict[str, Any]:
    return {
        "path": path.name,
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
    }


def _pass_at_k(report: EvalReport) -> float:
    value = report.scores.get("pass_at_k")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("eval report scores must contain finite pass_at_k")
    return float(value)


def _regression_gate_passed(candidate: float, baseline: float, min_improvement: float) -> bool:
    delta = candidate - baseline
    return delta > 0.0 and delta >= min_improvement


def run_training_loop(
    *,
    evidence_paths: Sequence[str | Path],
    golden_suite_path: str | Path,
    out_dir: str | Path,
    base_model: str,
    baseline_scores: Mapping[str, float],
    min_improvement: float = 0.0,
    training_backend: TrainingBackend | None = None,
    eval_backend: EvalBackend | None = None,
    serving_backend: ServingBackend | None = None,
    training_config: Mapping[str, Any] | None = None,
    eval_config: Mapping[str, Any] | None = None,
    serving_config: Mapping[str, Any] | None = None,
) -> TrainingLoopResult:
    """Run the slice-1 loop offline with deterministic mock backends by default.

    A candidate checkpoint is served only for evaluation.  It remains as the
    promoted endpoint only when the pass^k gate proves strict improvement;
    otherwise the serving backend is shut down and the checkpoint is discarded.
    """

    baseline = _validate_gate_inputs(baseline_scores, min_improvement)
    if not isinstance(base_model, str) or not base_model.strip():
        raise ValueError("base_model must be a non-empty string")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    collected = collect_loop_inputs(evidence_paths)
    failures_path = write_failure_collection(collected.failure_records, out / "failures.json")
    dataset = build_post_training_dataset(
        collected.positive_traces,
        collected.failure_records,
        out / "dataset.json",
    )
    evaluation_provenance = eval_provenance_for_suite(golden_suite_path)
    assert_train_eval_disjoint(dataset.provenance, evaluation_provenance)

    training_backend = training_backend or MockTrainingBackend()
    eval_backend = eval_backend or MockEvalBackend(pass_at_k=1.0)
    serving_backend = serving_backend or MockServingBackend()
    training_config_dict = dict(training_config or {})
    serving_config_dict = dict(serving_config or {})
    eval_config_dict = dict(eval_config or {})
    eval_config_dict["baseline_scores"] = dict(baseline_scores)
    eval_config_dict["min_improvement"] = float(min_improvement)

    checkpoint = training_backend.train(
        dataset_path=str(dataset.path),
        base_model=base_model,
        config=training_config_dict,
    )
    evaluation_endpoint = serving_backend.serve(checkpoint, config=serving_config_dict)
    try:
        report = eval_backend.evaluate(
            endpoint=evaluation_endpoint,
            suite_path=str(golden_suite_path),
            config=eval_config_dict,
        )
    except Exception:
        serving_backend.shutdown()
        raise

    candidate_pass_at_k = _pass_at_k(report)
    gate_passed = _regression_gate_passed(candidate_pass_at_k, baseline, float(min_improvement))
    if gate_passed:
        decision = "promoted"
        promoted_endpoint: str | None = evaluation_endpoint
    else:
        serving_backend.shutdown()
        decision = "discarded"
        promoted_endpoint = None

    checkpoint_path = out / "checkpoint.json"
    eval_report_path = out / "eval-report.json"
    write_json(checkpoint_path, _checkpoint_payload(checkpoint))
    write_json(eval_report_path, _eval_report_payload(report))

    all_mock = all(
        isinstance(backend, expected)
        for backend, expected in (
            (training_backend, MockTrainingBackend),
            (eval_backend, MockEvalBackend),
            (serving_backend, MockServingBackend),
        )
    )
    evidence = {
        "schema_version": LOOP_EVIDENCE_SCHEMA_VERSION,
        "mode": "mock" if all_mock else "custom-backends",
        "decision": decision,
        "base_model": base_model,
        "dataset": dataset.provenance.to_dict(),
        "evaluation": {
            "provenance": evaluation_provenance.to_dict(),
            "report": _report_dict(report),
            "gate": {
                "metric": "pass_at_k",
                "baseline": baseline,
                "candidate": candidate_pass_at_k,
                "delta": round(candidate_pass_at_k - baseline, 12),
                "min_improvement": float(min_improvement),
                "strict_improvement_required": True,
                "backend_reported_passed": report.passed,
                "passed": gate_passed,
            },
        },
        "checkpoint": _checkpoint_payload(checkpoint)["checkpoint"],
        "serving": {
            "adapter": type(serving_backend).__name__,
            "openai_compatible_port": True,
            "evaluation_endpoint": evaluation_endpoint,
            "promoted_endpoint": promoted_endpoint,
            "shutdown_after_discard": decision == "discarded",
        },
        "contamination_guard": {
            "enforced": True,
            "granularity": "task_id",
            "train_eval_overlap": [],
        },
        "digests": {
            "failure_collection": sha256_file(failures_path),
            "dataset": dataset.provenance.dataset_digest,
            "eval_suite": evaluation_provenance.suite_digest,
            "checkpoint": checkpoint.digest,
            "eval_report": report.report_digest,
            "training_config": canonical_digest(training_config_dict),
            "eval_config": canonical_digest(eval_config_dict),
            "serving_config": canonical_digest(serving_config_dict),
        },
        "artifacts": {
            "failures": _artifact_entry(failures_path),
            "dataset": _artifact_entry(dataset.path),
            "checkpoint": _artifact_entry(checkpoint_path),
            "eval_report": _artifact_entry(eval_report_path),
        },
        "notes": [
            "slice 1 exercises control-plane wiring only",
            "mock scores are explicit fixtures and are not evidence of model intelligence",
        ],
    }
    evidence_path = out / "loop-evidence.json"
    write_json(evidence_path, evidence)
    evidence_digest = sha256_file(evidence_path)

    return TrainingLoopResult(
        decision=decision,
        dataset_path=dataset.path,
        evidence_path=evidence_path,
        dataset_provenance=dataset.provenance,
        eval_provenance=evaluation_provenance,
        checkpoint=checkpoint,
        eval_report=report,
        endpoint=promoted_endpoint,
        evidence_digest=evidence_digest,
    )
