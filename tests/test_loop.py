from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import urllib.request
from collections import Counter
from pathlib import Path

import jsonschema
import pytest

from practicum.hashing import sha256_file
from practicum.loop import (
    EvalReport,
    LoopContaminationError,
    MockEvalBackend,
    MockSandboxBackend,
    MockServingBackend,
    SolverTrace,
    build_post_training_dataset,
    run_training_loop,
)
from practicum.models import PatchProposal
from practicum.patch import make_file_update_patch
from practicum.runner import run_task


class TwoStageDockerProvider:
    name = "test-loop-two-stage/v1"

    FINAL = """FROM python:3.12-slim
WORKDIR /app
RUN useradd --system --create-home app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
EXPOSE 8080
USER app
CMD [\"python\",\"app.py\"]
"""

    def propose(self, context) -> PatchProposal:
        current = context.read_file("Dockerfile")
        if "python:latest" in current:
            updated = current.replace("python:latest", "python:3.12-slim", 1)
            rationale = "stage one: pin only the base image"
        else:
            updated = self.FINAL
            rationale = "stage two: repair the remaining verifier failures"
        diff = make_file_update_patch("Dockerfile", current, updated)
        return PatchProposal(diff=diff, rationale=rationale, provider=self.name, cost_usd=0.0)


def _copy_golden_task(fixture_suite: Path, tmp_path: Path, task_name: str) -> Path:
    golden_root = tmp_path / "golden-suite"
    golden_root.mkdir()
    shutil.copytree(fixture_suite / task_name, golden_root / task_name)
    return golden_root


def _training_evidence(fixture_suite: Path, tmp_path: Path) -> Path:
    output = run_task(
        fixture_suite / "dockerfile-latest-no-user",
        out_root=tmp_path / "runs",
        provider=TwoStageDockerProvider(),
    )
    assert output.status.value == "solved"
    assert len(output.iterations) == 2
    return output.evidence_path


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _schema(repo_root: Path, name: str) -> dict:
    return _load_json(repo_root / "schemas" / f"{name}.schema.json")


def test_mock_loop_promotes_improved_checkpoint_and_hashes_evidence_chain(
    fixture_suite: Path,
    repo_root: Path,
    tmp_path: Path,
) -> None:
    evidence_path = _training_evidence(fixture_suite, tmp_path)
    golden_suite = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-add-cmd-missing")
    serving = MockServingBackend()

    result = run_training_loop(
        evidence_paths=[evidence_path],
        golden_suite_path=golden_suite,
        out_dir=tmp_path / "loop",
        base_model="mock-base/v0",
        baseline_scores={"pass_at_k": 0.50},
        eval_backend=MockEvalBackend(pass_at_k=0.75),
        serving_backend=serving,
    )

    assert result.decision == "promoted"
    assert result.endpoint is not None
    assert result.endpoint.startswith("mock+openai://")
    assert result.dataset_path.is_file()
    assert result.evidence_path.is_file()
    assert result.dataset_provenance.example_count == 2
    assert result.dataset_provenance.positive_count == 1
    assert result.dataset_provenance.correction_count == 1
    assert result.eval_report.passed is True

    dataset = _load_json(result.dataset_path)
    kinds = Counter(example["kind"] for example in dataset["examples"])
    assert kinds == {"positive": 1, "correction": 1}
    correction = next(example for example in dataset["examples"] if example["kind"] == "correction")
    assert correction["rejected"] != correction["chosen"]
    assert "-FROM python:latest" in correction["chosen"]
    assert correction["source_trace_digests"]
    for example in dataset["examples"]:
        assert "expectations" not in example["prompt"]
        assert "verify" not in json.loads(example["prompt"])

    failures = _load_json(tmp_path / "loop" / "failures.json")
    assert failures["failure_count"] == 1
    assert failures["failures"][0]["taxonomy"] == ["partial_repair"]

    loop_evidence = _load_json(result.evidence_path)
    assert loop_evidence["decision"] == "promoted"
    assert loop_evidence["contamination_guard"]["train_eval_overlap"] == []
    assert loop_evidence["digests"]["dataset"] == result.dataset_provenance.dataset_digest
    assert loop_evidence["digests"]["checkpoint"] == result.checkpoint.digest
    assert loop_evidence["digests"]["eval_report"] == result.eval_report.report_digest
    assert loop_evidence["artifacts"]["dataset"]["sha256"] == sha256_file(result.dataset_path)
    assert sha256_file(result.evidence_path) == result.evidence_digest

    jsonschema.validate(dataset, _schema(repo_root, "loop-dataset"))
    for example in dataset["examples"]:
        jsonschema.validate(example, _schema(repo_root, "loop-training-example"))
    jsonschema.validate(failures, _schema(repo_root, "loop-failure-collection"))
    jsonschema.validate(failures["failures"][0], _schema(repo_root, "loop-failure-record"))
    jsonschema.validate(_load_json(tmp_path / "loop" / "eval-report.json"), _schema(repo_root, "loop-eval-report"))
    jsonschema.validate(_load_json(tmp_path / "loop" / "checkpoint.json"), _schema(repo_root, "loop-checkpoint"))
    jsonschema.validate(loop_evidence, _schema(repo_root, "loop-evidence"))


def test_duplicate_positive_examples_are_content_deduplicated(tmp_path: Path) -> None:
    trace = SolverTrace(
        task_id="train-task",
        prompt='{"task_id":"train-task"}',
        completion="--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n",
        verification_passed=True,
        evidence_digest="a" * 64,
    )

    build = build_post_training_dataset([trace, trace], [], tmp_path / "dataset.json")

    assert build.provenance.example_count == 1
    assert build.provenance.positive_count == 1
    assert build.provenance.duplicate_count == 1


def test_mock_loop_needs_no_network_or_api_keys(
    fixture_suite: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_network(*args, **kwargs):  # pragma: no cover - should never be reached
        raise AssertionError("offline training loop attempted network access")

    monkeypatch.setattr(socket, "create_connection", fail_network)
    monkeypatch.setattr(socket.socket, "connect", fail_network)
    monkeypatch.setattr(urllib.request, "urlopen", fail_network)
    for key in list(os.environ):
        upper = key.upper()
        if any(marker in upper for marker in ("API", "TOKEN", "SECRET", "KEY")):
            monkeypatch.delenv(key, raising=False)

    evidence_path = _training_evidence(fixture_suite, tmp_path)
    golden_suite = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-add-cmd-missing")
    result = run_training_loop(
        evidence_paths=[evidence_path],
        golden_suite_path=golden_suite,
        out_dir=tmp_path / "loop",
        base_model="mock-base/v0",
        baseline_scores={"pass_at_k": 0.50},
        eval_backend=MockEvalBackend(pass_at_k=0.75),
    )

    assert result.decision == "promoted"


def test_mock_loop_discards_checkpoint_when_pass_at_k_does_not_improve(
    fixture_suite: Path,
    tmp_path: Path,
) -> None:
    evidence_path = _training_evidence(fixture_suite, tmp_path)
    golden_suite = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-add-cmd-missing")
    serving = MockServingBackend()

    result = run_training_loop(
        evidence_paths=[evidence_path],
        golden_suite_path=golden_suite,
        out_dir=tmp_path / "loop",
        base_model="mock-base/v0",
        baseline_scores={"pass_at_k": 0.50},
        eval_backend=MockEvalBackend(pass_at_k=0.50),
        serving_backend=serving,
    )

    assert result.decision == "discarded"
    assert result.endpoint is None
    assert result.eval_report.passed is False
    assert serving.shutdown_count == 1
    loop_evidence = _load_json(result.evidence_path)
    assert loop_evidence["decision"] == "discarded"
    assert loop_evidence["evaluation"]["gate"]["strict_improvement_required"] is True


class LenientEvalBackend:
    """Broken double: reports pass even when the measured score did not improve."""

    def evaluate(self, *, endpoint: str, suite_path: str, config: dict) -> EvalReport:
        return EvalReport(
            suite=Path(suite_path).name,
            scores={"pass_at_k": 0.50},
            passed=True,
            sample_count=1,
            report_digest="0" * 64,
            details={"endpoint": endpoint},
        )


def test_pipeline_recomputes_regression_gate_instead_of_trusting_backend_pass_flag(
    fixture_suite: Path,
    tmp_path: Path,
) -> None:
    evidence_path = _training_evidence(fixture_suite, tmp_path)
    golden_suite = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-add-cmd-missing")

    result = run_training_loop(
        evidence_paths=[evidence_path],
        golden_suite_path=golden_suite,
        out_dir=tmp_path / "loop",
        base_model="mock-base/v0",
        baseline_scores={"pass_at_k": 0.50},
        eval_backend=LenientEvalBackend(),
    )

    assert result.eval_report.passed is True
    assert result.decision == "discarded"
    assert result.endpoint is None


def test_pipeline_rejects_eval_report_without_sha256_digest(
    fixture_suite: Path,
    tmp_path: Path,
) -> None:
    class InvalidDigestEvalBackend(LenientEvalBackend):
        def evaluate(self, *, endpoint: str, suite_path: str, config: dict) -> EvalReport:
            report = super().evaluate(endpoint=endpoint, suite_path=suite_path, config=config)
            return EvalReport(
                suite=report.suite,
                scores=report.scores,
                passed=report.passed,
                sample_count=report.sample_count,
                report_digest="not-a-sha256",
                details=report.details,
            )

    evidence_path = _training_evidence(fixture_suite, tmp_path)
    golden_suite = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-add-cmd-missing")

    with pytest.raises(ValueError, match="report_digest"):
        run_training_loop(
            evidence_paths=[evidence_path],
            golden_suite_path=golden_suite,
            out_dir=tmp_path / "loop",
            base_model="mock-base/v0",
            baseline_scores={"pass_at_k": 0.50},
            eval_backend=InvalidDigestEvalBackend(),
        )


def test_loop_artifacts_are_deterministic_for_identical_inputs(
    fixture_suite: Path,
    tmp_path: Path,
) -> None:
    evidence_path = _training_evidence(fixture_suite, tmp_path)
    golden_suite = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-add-cmd-missing")

    first = run_training_loop(
        evidence_paths=[evidence_path],
        golden_suite_path=golden_suite,
        out_dir=tmp_path / "loop-a",
        base_model="mock-base/v0",
        baseline_scores={"pass_at_k": 0.50},
        eval_backend=MockEvalBackend(pass_at_k=0.75),
    )
    second = run_training_loop(
        evidence_paths=[evidence_path],
        golden_suite_path=golden_suite,
        out_dir=tmp_path / "loop-b",
        base_model="mock-base/v0",
        baseline_scores={"pass_at_k": 0.50},
        eval_backend=MockEvalBackend(pass_at_k=0.75),
    )

    assert first.dataset_provenance.dataset_digest == second.dataset_provenance.dataset_digest
    assert first.checkpoint.digest == second.checkpoint.digest
    assert first.eval_report.report_digest == second.eval_report.report_digest
    assert first.evidence_digest == second.evidence_digest
    assert first.dataset_path.read_bytes() == second.dataset_path.read_bytes()
    assert first.evidence_path.read_bytes() == second.evidence_path.read_bytes()


def test_train_eval_task_overlap_is_rejected_before_training(
    fixture_suite: Path,
    tmp_path: Path,
) -> None:
    evidence_path = _training_evidence(fixture_suite, tmp_path)
    contaminated_goldens = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-latest-no-user")

    with pytest.raises(LoopContaminationError, match="train/eval overlap"):
        run_training_loop(
            evidence_paths=[evidence_path],
            golden_suite_path=contaminated_goldens,
            out_dir=tmp_path / "loop",
            base_model="mock-base/v0",
            baseline_scores={"pass_at_k": 0.0},
            eval_backend=MockEvalBackend(pass_at_k=1.0),
        )

    assert not (tmp_path / "loop" / "checkpoint.json").exists()


def test_mock_sandbox_is_deterministic_and_never_executes_the_command(tmp_path: Path) -> None:
    created = tmp_path / "created-by-command.txt"
    command = [
        sys.executable,
        "-c",
        f"open({str(created)!r}, 'w', encoding='utf-8').write('must not exist')",
    ]

    result = MockSandboxBackend().execute(command, workdir=str(tmp_path), timeout_s=1)

    assert result.exit_code == 0
    assert result.duration_s == 0.0
    assert not created.exists()


def test_loop_cli_end_to_end_mock_offline(fixture_suite: Path, tmp_path: Path, capsys) -> None:
    """The loop CLI runs the full offline control plane in one command."""
    from practicum.cli import main

    evidence_path = _training_evidence(fixture_suite, tmp_path)
    golden_suite = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-add-cmd-missing")
    out_dir = tmp_path / "loop-cli"

    exit_code = main(
        [
            "loop",
            "--evidence", str(evidence_path),
            "--golden-suite", str(golden_suite),
            "--out", str(out_dir),
            "--base-model", "mock-base/v0",
            "--baseline-pass-at-k", "0.5",
            "--format", "json",
        ]
    )
    assert exit_code == 0
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["schema_version"] == "practicum.cli-result/v1alpha1"
    assert envelope["ok"] is True
    assert envelope["result"]["decision"] == "promoted"
    assert envelope["result"]["backend_mode"] == "mock"
    assert "mock_fixture_warning" in envelope["result"]
    for artifact in ("failures.json", "dataset.json", "checkpoint.json", "eval-report.json", "loop-evidence.json"):
        assert (out_dir / artifact).is_file(), artifact


def test_loop_cli_discard_decision_when_gate_fails(fixture_suite: Path, tmp_path: Path, capsys) -> None:
    from practicum.cli import main

    evidence_path = _training_evidence(fixture_suite, tmp_path)
    golden_suite = _copy_golden_task(fixture_suite, tmp_path, "dockerfile-add-cmd-missing")
    out_dir = tmp_path / "loop-cli-discard"

    exit_code = main(
        [
            "loop",
            "--evidence", str(evidence_path),
            "--golden-suite", str(golden_suite),
            "--out", str(out_dir),
            "--base-model", "mock-base/v0",
            "--baseline-pass-at-k", "0.5",
            "--mock-pass-at-k", "0.25",
            "--format", "json",
        ]
    )
    assert exit_code == 0
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["result"]["decision"] == "discarded"
    assert envelope["result"]["endpoint"] is None
