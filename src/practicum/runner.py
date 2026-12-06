"""Offline solver-loop orchestration and evidence production."""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .errors import PatchError, PatchSafetyError, ProviderError
from .evidence import artifact_manifest, cost_placeholder, environment_info, write_json
from .hashing import hash_directory, sha256_bytes
from .models import IterationRecord, RunOutput, Status, TaskSpec, VerificationResult
from .patch import apply_unified_diff
from .providers.base import SolverContext, SolverProvider
from .providers.mock import MockRepairProvider
from .report import render_run_report, render_suite_report
from .safety import safe_task_slug
from .task import load_task
from .verifiers.infra import InfrastructureConfigVerifier, Verifier


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _allocate_run_dir(out_root: Path, task_id: str, input_hash: str) -> Path:
    out_root.mkdir(parents=True, exist_ok=True)
    stamp = _utc_now().strftime("%Y%m%dT%H%M%S%fZ")
    base = f"{safe_task_slug(task_id)}-{stamp}-{input_hash[:10]}"
    candidate = out_root / base
    suffix = 2
    while candidate.exists():
        candidate = out_root / f"{base}-{suffix}"
        suffix += 1
    candidate.mkdir(parents=True)
    return candidate


def _copy_fixture_inputs(task: TaskSpec, run_dir: Path) -> tuple[Path, str, list[dict[str, Any]]]:
    if task.source_dir is None:
        raise ValueError("cannot copy fixture inputs for an embedded task specification")
    input_root = task.source_dir / "input"
    input_hash, _source_manifest = hash_directory(input_root)
    workspace = run_dir / "workspace"
    artifact_input = run_dir / "artifacts" / "input"
    # Preserve rather than follow any symlink that appears after validation;
    # the copied-tree hash below then fails loudly instead of silently copying
    # outside content into evidence.
    shutil.copytree(input_root, workspace, symlinks=True)
    shutil.copytree(input_root, artifact_input, symlinks=True)
    workspace_hash, _workspace_manifest = hash_directory(workspace)
    artifact_hash, artifact_manifest = hash_directory(artifact_input)
    if workspace_hash != artifact_hash:
        raise RuntimeError("workspace and portable input artifact copies differ")
    if artifact_hash != input_hash:
        raise RuntimeError("copied input hash does not match the pre-run source hash")
    return workspace, artifact_hash, artifact_manifest


def _copy_final_workspace(workspace: Path, final_dir: Path) -> None:
    if final_dir.exists():
        shutil.rmtree(final_dir)
    final_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(workspace, final_dir, symlinks=True)


def _safe_verify(verifier: Verifier, task: TaskSpec, workspace: Path) -> VerificationResult:
    try:
        return verifier.verify(task, workspace)
    except (OSError, TypeError, ValueError) as exc:
        name = getattr(verifier, "name", type(verifier).__name__)
        return VerificationResult(
            name,
            False,
            (),
            completed=False,
            error=f"verifier internal error ({type(exc).__name__}): {exc}",
        )


def status_for_verification(verification: VerificationResult) -> tuple[Status, str]:
    """Map a completed independent judgement to the contractual terminal status."""

    if not verification.completed:
        return Status.VERIFIER_FAILED, "verifier_error: independent verification did not complete"
    if verification.passed:
        return Status.SOLVED, "all applicable verifier checks passed"
    if verification.passed_count > 0:
        return (
            Status.PARTIALLY_SOLVED,
            f"verification completed with {verification.passed_count}/{verification.required_count} checks passing",
        )
    return Status.VERIFIER_FAILED, "verification completed with zero passing required checks"


def _changed_paths(initial_manifest: list[dict[str, Any]], final_manifest: list[dict[str, Any]]) -> list[str]:
    before = {entry["path"]: entry["sha256"] for entry in initial_manifest}
    after = {entry["path"]: entry["sha256"] for entry in final_manifest}
    return sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))


def run_task(
    task_reference: str | Path,
    *,
    out_root: str | Path,
    provider: SolverProvider | None = None,
    max_iterations: int | None = None,
    verifier: Verifier | None = None,
) -> RunOutput:
    """Run one repair task and write a portable evidence bundle.

    The solver boundary is strict: providers return unified diffs only.  The
    runner applies those diffs to an isolated copy, invokes an independent
    verifier, and never passes verifier expectations to the provider context.
    """

    task = load_task(task_reference)
    provider = provider or MockRepairProvider()
    verifier = verifier or InfrastructureConfigVerifier()
    iterations_limit = max_iterations if max_iterations is not None else task.max_iterations
    if isinstance(iterations_limit, bool) or not isinstance(iterations_limit, int) or not 1 <= iterations_limit <= 10:
        raise ValueError("max_iterations must be an integer in [1, 10]")

    # Hash before creating the run directory; the same manifest is later used
    # to prove the immutable source fixture did not change.
    if task.source_dir is None:
        raise ValueError("run_task requires a filesystem-backed task fixture")
    input_hash_before, initial_manifest = hash_directory(task.source_dir / "input")
    out_root_path = Path(out_root)
    run_dir = _allocate_run_dir(out_root_path, task.task_id, input_hash_before)
    workspace, input_hash_copied, _copied_manifest = _copy_fixture_inputs(task, run_dir)
    if input_hash_copied != input_hash_before:
        raise RuntimeError("input hash changed while preparing the isolated workspace")

    started_at = _utc_now()
    started_counter = time.perf_counter()
    records: list[IterationRecord] = []
    feedback: tuple[str, ...] = ()
    final_verification: VerificationResult | None = None
    candidate_exists = False
    unsafe_rejected = False
    unsafe_reason: str | None = None

    for iteration_number in range(1, iterations_limit + 1):
        iteration_started = time.perf_counter()
        proposal = None
        proposal_error: str | None = None
        patch_sha256: str | None = None
        patch_artifact: str | None = None
        apply_status = "not_attempted"
        apply_error: str | None = None
        changed_files: tuple[str, ...] = ()

        context = SolverContext(
            task=task.solver_view(),
            workspace=workspace,
            iteration=iteration_number,
            max_iterations=iterations_limit,
            verifier_feedback=feedback,
        )
        try:
            proposal = provider.propose(context)
        except ProviderError as exc:
            proposal_error = str(exc)

        if proposal is not None:
            patch_relative = f"artifacts/iterations/{iteration_number:03d}.patch"
            patch_path = run_dir.joinpath(*patch_relative.split("/"))
            patch_path.parent.mkdir(parents=True, exist_ok=True)
            patch_path.write_text(proposal.diff, encoding="utf-8", newline="\n")
            patch_sha256 = sha256_bytes(proposal.diff.encode("utf-8"))
            patch_artifact = patch_relative
            try:
                changed_files = tuple(apply_unified_diff(workspace, proposal.diff))
                apply_status = "applied"
                candidate_exists = True
            except PatchSafetyError as exc:
                apply_status = "rejected"
                apply_error = str(exc)
                unsafe_rejected = True
                unsafe_reason = str(exc)
            except PatchError as exc:
                apply_status = "error"
                apply_error = str(exc)

        verification: VerificationResult | None = None
        # Re-verifying the latest candidate after a malformed follow-up patch is
        # deliberate: the final judgement must describe the actual workspace,
        # not the provider's most recent claim or failure mode.
        if candidate_exists and not unsafe_rejected:
            verification = _safe_verify(verifier, task, workspace)
            final_verification = verification
            feedback = verification.failing_messages()
            if verification.error:
                feedback = (verification.error,)

        duration_ms = (time.perf_counter() - iteration_started) * 1000.0
        records.append(
            IterationRecord(
                iteration=iteration_number,
                duration_ms=duration_ms,
                proposal=proposal,
                proposal_error=proposal_error,
                patch_sha256=patch_sha256,
                patch_artifact=patch_artifact,
                apply_status=apply_status,
                apply_error=apply_error,
                changed_files=changed_files,
                verification=verification,
            )
        )

        if unsafe_rejected:
            break
        if verification is not None and verification.completed and verification.passed:
            break

    ended_at = _utc_now()
    total_duration_ms = (time.perf_counter() - started_counter) * 1000.0

    final_dir = run_dir / "artifacts" / "final"
    _copy_final_workspace(workspace, final_dir)
    final_hash, final_manifest = hash_directory(final_dir)

    input_hash_after, _after_manifest = hash_directory(task.source_dir / "input")
    if input_hash_after != input_hash_before:
        raise RuntimeError(
            f"source fixture input for {task.task_id!r} changed during the run; refusing to write trustworthy evidence"
        )

    if unsafe_rejected:
        status = Status.UNSAFE_REJECTED
        outcome_reason = f"unsafe proposal rejected before verification: {unsafe_reason}"
    elif final_verification is None:
        status = Status.BLOCKED
        outcome_reason = "no candidate patch was successfully applied, so no independently verifiable state exists"
    else:
        status, outcome_reason = status_for_verification(final_verification)

    iteration_dicts: list[dict[str, Any]] = []
    patch_texts: list[str] = []
    for record in records:
        record_dict = record.to_dict()
        if record.patch_artifact:
            patch_path = run_dir.joinpath(*record.patch_artifact.split("/"))
            patch_text = patch_path.read_text(encoding="utf-8") if patch_path.is_file() else ""
            patch_texts.append(patch_text)
            record_dict["patch_unified_diff"] = patch_text
        else:
            patch_texts.append("")
        iteration_dicts.append(record_dict)

    proposal_costs = [
        record.proposal.cost_usd
        for record in records
        if record.proposal is not None and record.proposal.cost_usd is not None
    ]
    total_cost: float | None
    if proposal_costs and len(proposal_costs) == sum(1 for record in records if record.proposal is not None):
        total_cost = round(sum(proposal_costs), 8)
    else:
        total_cost = None

    artifact_entries = artifact_manifest(run_dir)
    evidence = {
        "schema_version": "practicum.evidence/v1alpha1",
        "bundle_id": run_dir.name,
        "created_at": _iso(ended_at),
        "task": {
            "id": task.task_id,
            "kind": task.kind,
            "title": task.title,
            "summary": task.summary,
            "spec": task.to_dict(),
        },
        "input": {
            "sha256": input_hash_before,
            "source_sha256_after": input_hash_after,
            "source_unchanged": input_hash_after == input_hash_before,
            "manifest": initial_manifest,
        },
        "solver": {
            "provider": provider.name,
            "max_iterations": iterations_limit,
            "iterations_used": len(records),
            "boundary": "patch generation plus offline validation only; no production mutation or network access is performed by the local mock runtime",
            "provider_received_verifier_expectations": False,
        },
        "iterations": iteration_dicts,
        "verification": final_verification.to_dict() if final_verification is not None else None,
        "outcome": {
            "status": status.value,
            "reason": outcome_reason,
            "iterations_used": len(records),
            "changed_files": _changed_paths(initial_manifest, final_manifest),
            "final_fileset_sha256": final_hash,
        },
        "artifacts": artifact_entries,
        "environment": environment_info(),
        "cost": cost_placeholder(total_cost, provider_name=provider.name),
        "timing": {
            "started_at": _iso(started_at),
            "ended_at": _iso(ended_at),
            "total_duration_ms": round(total_duration_ms, 3),
            "note": "wall-clock orchestration timing for diagnosis only; not a solver quality metric",
        },
        "replay": {
            "embedded_task_spec": True,
            "input_artifact_root": "artifacts/input",
            "final_artifact_root": "artifacts/final",
            "command": "practicum replay <this-bundle-directory>",
        },
    }

    evidence_path = run_dir / "evidence.json"
    write_json(evidence_path, evidence)
    report_path = run_dir / "report.md"
    report_path.write_text(render_run_report(evidence), encoding="utf-8", newline="\n")

    return RunOutput(
        task_id=task.task_id,
        status=status,
        run_dir=run_dir,
        evidence_path=evidence_path,
        report_path=report_path,
        iterations=tuple(records),
        outcome_reason=outcome_reason,
    )


@dataclass(frozen=True)
class SuiteOutput:
    suite_dir: Path
    summary_path: Path
    report_path: Path
    results: tuple[RunOutput, ...]

    @property
    def all_solved(self) -> bool:
        return all(result.status == Status.SOLVED for result in self.results)

    def to_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for result in self.results:
            counts[result.status.value] = counts.get(result.status.value, 0) + 1
        return {
            "schema_version": "practicum.suite-result/v1alpha1",
            "suite_dir": str(self.suite_dir),
            "summary_path": str(self.summary_path),
            "report_path": str(self.report_path),
            "task_count": len(self.results),
            "status_counts": counts,
            "all_solved": self.all_solved,
            "results": [result.to_dict() for result in self.results],
        }


def discover_tasks(suite_path: str | Path) -> list[Path]:
    """Discover direct-child task directories in a solver-pack suite."""

    root = Path(suite_path)
    if not root.is_dir():
        raise ValueError(f"suite path {root} is not a directory")
    task_dirs = sorted(path.parent for path in root.glob("*/task.yaml"))
    if not task_dirs:
        raise ValueError(f"suite path {root} contains no direct-child task.yaml files")
    return task_dirs


def run_suite(
    suite_path: str | Path,
    *,
    out_root: str | Path,
    provider: SolverProvider | None = None,
    max_iterations: int | None = None,
) -> SuiteOutput:
    """Run every task in deterministic path order and write a suite summary."""

    suite = Path(suite_path)
    out = Path(out_root)
    out.mkdir(parents=True, exist_ok=True)
    bundle_root = out / "bundles"
    outputs: list[RunOutput] = []
    for task_dir in discover_tasks(suite):
        outputs.append(
            run_task(
                task_dir,
                out_root=bundle_root,
                provider=provider,
                max_iterations=max_iterations,
            )
        )

    rows = []
    for output in outputs:
        try:
            evidence_rel = output.evidence_path.relative_to(out).as_posix()
        except ValueError:
            evidence_rel = str(output.evidence_path)
        rows.append(
            {
                "task_id": output.task_id,
                "status": output.status.value,
                "iterations": len(output.iterations),
                "outcome_reason": output.outcome_reason,
                "evidence_path": evidence_rel,
            }
        )

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    summary = {
        "schema_version": "practicum.suite/v1alpha1",
        "suite_path": str(suite),
        "created_at": _iso(_utc_now()),
        "task_count": len(rows),
        "status_counts": counts,
        "results": rows,
        "note": "fixture regression summary; not a benchmark leaderboard or production-readiness claim",
    }
    summary_path = out / "suite-summary.json"
    write_json(summary_path, summary)
    report_path = out / "suite-report.md"
    report_path.write_text(render_suite_report(rows, suite_path=str(suite)), encoding="utf-8", newline="\n")
    return SuiteOutput(out, summary_path, report_path, tuple(outputs))
