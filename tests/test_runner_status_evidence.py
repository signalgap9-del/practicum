from __future__ import annotations

import json
from pathlib import Path

import pytest

from practicum.errors import ProviderError
from practicum.evidence import check_artifact_integrity
from practicum.models import (
    CheckResult,
    PatchProposal,
    Status,
    VerificationResult,
)
from practicum.patch import make_file_update_patch
from practicum.runner import run_task, status_for_verification


def _verification(passes: list[bool], *, completed: bool = True) -> VerificationResult:
    checks = tuple(
        CheckResult(f"check.{index}", passed, "synthetic")
        for index, passed in enumerate(passes, start=1)
    )
    if completed:
        return VerificationResult("synthetic", all(passes), checks, completed=True)
    return VerificationResult("synthetic", False, (), completed=False, error="synthetic verifier error")


def test_status_mapping_is_exact() -> None:
    assert status_for_verification(_verification([True, True]))[0] == Status.SOLVED
    assert status_for_verification(_verification([True, False]))[0] == Status.PARTIALLY_SOLVED
    assert status_for_verification(_verification([False, False]))[0] == Status.VERIFIER_FAILED
    status, reason = status_for_verification(_verification([], completed=False))
    assert status == Status.VERIFIER_FAILED
    assert "verifier_error" in reason


def test_mock_run_solves_and_preserves_original_fixture(fixture_suite: Path, tmp_path: Path) -> None:
    task_dir = fixture_suite / "dockerfile-latest-no-user"
    original_file = task_dir / "input" / "Dockerfile"
    before = original_file.read_bytes()

    output = run_task(task_dir, out_root=tmp_path)

    assert output.status == Status.SOLVED
    assert len(output.iterations) == 1
    assert original_file.read_bytes() == before
    assert output.evidence_path.is_file()
    assert output.report_path.is_file()

    evidence = json.loads(output.evidence_path.read_text(encoding="utf-8"))
    assert evidence["schema_version"] == "practicum.evidence/v1alpha1"
    assert evidence["input"]["source_unchanged"] is True
    assert evidence["solver"]["provider_received_verifier_expectations"] is False
    assert evidence["outcome"]["status"] == "solved"
    assert evidence["verification"]["passed"] is True
    assert evidence["cost"]["total_usd"] == 0.0
    assert evidence["timing"]["total_duration_ms"] >= 0
    assert evidence["iterations"][0]["patch_unified_diff"].startswith("--- a/Dockerfile")
    assert evidence["artifacts"]

    integrity = check_artifact_integrity(output.run_dir, evidence)
    assert integrity["passed"], integrity["failures"]


class TwoStageDockerProvider:
    name = "test-two-stage/v1"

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
            rationale = "stage two: respond to verifier feedback with user/port repair"
        diff = make_file_update_patch("Dockerfile", current, updated)
        return PatchProposal(diff=diff, rationale=rationale, provider=self.name, cost_usd=0.0)


def test_bounded_repair_uses_second_iteration_after_verifier_feedback(fixture_suite: Path, tmp_path: Path) -> None:
    output = run_task(
        fixture_suite / "dockerfile-latest-no-user",
        out_root=tmp_path,
        provider=TwoStageDockerProvider(),
    )
    assert output.status == Status.SOLVED
    assert len(output.iterations) == 2
    assert output.iterations[0].verification is not None
    assert not output.iterations[0].verification.passed
    assert output.iterations[1].verification is not None
    assert output.iterations[1].verification.passed


class AlwaysBlockedProvider:
    name = "test-blocked/v1"

    def propose(self, context) -> PatchProposal:
        raise ProviderError("synthetic provider incapability")


def test_no_applied_candidate_is_blocked(fixture_suite: Path, tmp_path: Path) -> None:
    output = run_task(
        fixture_suite / "dockerfile-latest-no-user",
        out_root=tmp_path,
        provider=AlwaysBlockedProvider(),
        max_iterations=2,
    )
    assert output.status == Status.BLOCKED
    assert len(output.iterations) == 2
    evidence = json.loads(output.evidence_path.read_text(encoding="utf-8"))
    assert evidence["verification"] is None
    assert "no candidate patch" in evidence["outcome"]["reason"]


class UnsafeProvider:
    name = "test-unsafe/v1"

    def propose(self, context) -> PatchProposal:
        malicious = """--- a/../escape.txt
+++ b/../escape.txt
@@ -0,0 +1 @@
+evil
"""
        return PatchProposal(diff=malicious, rationale="synthetic unsafe path", provider=self.name, cost_usd=0.0)


def test_unsafe_patch_rejected_and_original_input_is_not_mutated(fixture_suite: Path, tmp_path: Path) -> None:
    task_dir = fixture_suite / "dockerfile-latest-no-user"
    original_file = task_dir / "input" / "Dockerfile"
    before = original_file.read_bytes()

    output = run_task(task_dir, out_root=tmp_path, provider=UnsafeProvider())

    assert output.status == Status.UNSAFE_REJECTED
    assert len(output.iterations) == 1
    assert output.iterations[0].apply_status == "rejected"
    assert original_file.read_bytes() == before
    assert not (output.run_dir / "escape.txt").exists()

    evidence = json.loads(output.evidence_path.read_text(encoding="utf-8"))
    assert evidence["outcome"]["status"] == "unsafe_rejected"
    assert evidence["input"]["source_unchanged"] is True
    input_hash = evidence["input"]["sha256"]
    assert evidence["outcome"]["final_fileset_sha256"] == input_hash


class ContractViolatingProvider:
    name = "test-contract-violating/v1"

    def propose(self, context) -> PatchProposal:
        raise RuntimeError("synthetic adapter bug")


def test_unexpected_provider_exception_propagates_loudly(fixture_suite: Path, tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="synthetic adapter bug"):
        run_task(
            fixture_suite / "dockerfile-latest-no-user",
            out_root=tmp_path,
            provider=ContractViolatingProvider(),
        )


class ExpectedErrorVerifier:
    name = "test-expected-error-verifier/v1"

    def verify(self, task, workspace) -> VerificationResult:
        raise ValueError("synthetic verifier operational error")


def test_expected_verifier_error_is_incomplete_verifier_failure(fixture_suite: Path, tmp_path: Path) -> None:
    output = run_task(
        fixture_suite / "dockerfile-latest-no-user",
        out_root=tmp_path,
        verifier=ExpectedErrorVerifier(),
    )
    assert output.status == Status.VERIFIER_FAILED
    assert "verifier_error" in output.outcome_reason
    evidence = json.loads(output.evidence_path.read_text(encoding="utf-8"))
    assert evidence["verification"]["completed"] is False
    assert "synthetic verifier operational error" in evidence["verification"]["error"]

