"""Core typed models for Practicum."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from .errors import TaskValidationError


class Status(str, Enum):
    """Terminal run statuses.

    Exact semantics are contractual and documented in ``README.md`` and
    ``docs/architecture.md``. In short:

    - ``SOLVED``: every applicable verifier check passed.
    - ``PARTIALLY_SOLVED``: verification completed, at least one check passed,
      and at least one check failed.
    - ``VERIFIER_FAILED``: verification completed with zero passing checks, or
      verification could not complete; evidence carries the distinguishing
      reason. No correctness credit is granted in either case.
    - ``BLOCKED``: no independently verifiable candidate was produced.
    - ``UNSAFE_REJECTED``: a proposal crossed the workspace/safety boundary;
      the run halted immediately.
    """

    SOLVED = "solved"
    PARTIALLY_SOLVED = "partially_solved"
    VERIFIER_FAILED = "verifier_failed"
    BLOCKED = "blocked"
    UNSAFE_REJECTED = "unsafe_rejected"


def _require_nonempty_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TaskValidationError(f"{field_name} must be a non-empty string")
    return value


def _validate_finite_nonnegative(value: float | None, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative finite number or null")
    return float(value)


@dataclass(frozen=True)
class SolverTask:
    """The provider-visible task view.

    Verifier expectations are deliberately absent. This is a trust-boundary
    interface, not a security boundary against malicious in-process Python: a
    provider is told the repair objective and files, but it is not handed the
    oracle as part of the solver contract.
    """

    task_id: str
    kind: str
    title: str
    summary: str
    input_files: tuple[str, ...]
    goal: Mapping[str, Any] = field(default_factory=dict)
    max_iterations: int = 3

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "kind": self.kind,
            "title": self.title,
            "summary": self.summary,
            "input_files": list(self.input_files),
            "goal": dict(self.goal),
            "max_iterations": self.max_iterations,
        }


@dataclass(frozen=True)
class TaskSpec:
    """A complete machine-readable repair task."""

    schema_version: str
    task_id: str
    kind: str
    title: str
    summary: str
    input_files: tuple[str, ...]
    goal: Mapping[str, Any]
    expectations: tuple[Mapping[str, Any], ...]
    max_iterations: int
    explanation: str
    metadata: Mapping[str, Any] = field(default_factory=dict)
    source_dir: Path | None = field(default=None, repr=False, compare=False)

    def solver_view(self) -> SolverTask:
        return SolverTask(
            task_id=self.task_id,
            kind=self.kind,
            title=self.title,
            summary=self.summary,
            input_files=self.input_files,
            goal=dict(self.goal),
            max_iterations=self.max_iterations,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize without machine-local source paths."""

        return {
            "schema_version": self.schema_version,
            "id": self.task_id,
            "kind": self.kind,
            "title": self.title,
            "summary": self.summary,
            "input": {"directory": "input", "files": list(self.input_files)},
            "goal": dict(self.goal),
            "solver": {"max_iterations": self.max_iterations},
            "verify": {"expectations": [dict(item) for item in self.expectations]},
            "explanation": self.explanation,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class CheckResult:
    """One independent verifier check outcome."""

    check_id: str
    passed: bool
    message: str
    severity: str = "error"
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_nonempty_string(self.check_id, "check_id")
        _require_nonempty_string(self.message, "check message")
        if self.severity not in {"error", "warning"}:
            raise ValueError("check severity must be 'error' or 'warning'")
        if not isinstance(self.evidence, Mapping):
            raise TypeError("check evidence must be a mapping")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.check_id,
            "passed": self.passed,
            "message": self.message,
            "severity": self.severity,
            "evidence": dict(self.evidence),
        }


@dataclass(frozen=True)
class VerificationResult:
    """Aggregate output of an independent verifier."""

    verifier: str
    passed: bool
    checks: tuple[CheckResult, ...]
    completed: bool = True
    error: str | None = None

    def __post_init__(self) -> None:
        _require_nonempty_string(self.verifier, "verifier")
        object.__setattr__(self, "checks", tuple(self.checks))
        if not all(isinstance(check, CheckResult) for check in self.checks):
            raise ValueError("verification checks must be CheckResult objects")
        if self.completed and not self.checks:
            raise ValueError("a completed verification must contain at least one check")
        if not self.completed and self.passed:
            raise ValueError("an incomplete verification cannot pass")
        if self.completed and self.error is not None:
            raise ValueError("a completed verification cannot carry an internal error")
        if not self.completed and not self.error:
            raise ValueError("an incomplete verification requires an error message")
        if self.completed:
            expected_passed = all(check.passed for check in self.checks if check.severity == "error")
            if self.passed != expected_passed:
                raise ValueError("passed must exactly reflect whether all required checks passed")

    @property
    def passed_count(self) -> int:
        return sum(1 for check in self.checks if check.passed and check.severity == "error")

    @property
    def required_count(self) -> int:
        return sum(1 for check in self.checks if check.severity == "error")

    @property
    def failed_count(self) -> int:
        return self.required_count - self.passed_count

    @property
    def score(self) -> float:
        if self.required_count == 0:
            return 0.0
        return self.passed_count / self.required_count

    def failing_messages(self) -> tuple[str, ...]:
        return tuple(
            f"{check.check_id}: {check.message}"
            for check in self.checks
            if not check.passed and check.severity == "error"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "verifier": self.verifier,
            "passed": self.passed,
            "completed": self.completed,
            "error": self.error,
            "score": round(self.score, 6),
            "passed_checks": self.passed_count,
            "failed_checks": self.failed_count,
            "required_checks": self.required_count,
            "checks": [check.to_dict() for check in self.checks],
        }


@dataclass(frozen=True)
class PatchProposal:
    """A unified-diff proposal returned by a solver provider."""

    diff: str
    rationale: str
    provider: str
    model: str | None = None
    cost_usd: float | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _require_nonempty_string(self.diff, "patch diff")
        _require_nonempty_string(self.rationale, "patch rationale")
        _require_nonempty_string(self.provider, "provider")
        if self.model is not None:
            _require_nonempty_string(self.model, "model")
        object.__setattr__(self, "cost_usd", _validate_finite_nonnegative(self.cost_usd, "cost_usd"))
        if not isinstance(self.metadata, Mapping):
            raise TypeError("proposal metadata must be a mapping")

    def public_metadata(self) -> dict[str, Any]:
        """Return metadata with common secret-looking keys removed."""

        redacted: dict[str, Any] = {}
        for key, value in self.metadata.items():
            lowered = str(key).lower()
            if any(marker in lowered for marker in ("token", "secret", "password", "api_key", "apikey")):
                redacted[str(key)] = "<redacted>"
            else:
                redacted[str(key)] = value
        return redacted


@dataclass(frozen=True)
class IterationRecord:
    """One solver/verifier loop iteration."""

    iteration: int
    duration_ms: float
    proposal: PatchProposal | None = None
    proposal_error: str | None = None
    patch_sha256: str | None = None
    patch_artifact: str | None = None
    apply_status: str = "not_attempted"
    apply_error: str | None = None
    changed_files: tuple[str, ...] = ()
    verification: VerificationResult | None = None

    def __post_init__(self) -> None:
        if not 1 <= self.iteration:
            raise ValueError("iteration must be one-based")
        _validate_finite_nonnegative(self.duration_ms, "duration_ms")
        if self.apply_status not in {"applied", "rejected", "error", "not_attempted"}:
            raise ValueError("invalid apply_status")
        object.__setattr__(self, "changed_files", tuple(self.changed_files))

    def to_dict(self) -> dict[str, Any]:
        proposal_dict: dict[str, Any] | None = None
        if self.proposal is not None:
            proposal_dict = {
                "provider": self.proposal.provider,
                "model": self.proposal.model,
                "rationale": self.proposal.rationale,
                "cost_usd": self.proposal.cost_usd,
                "metadata": self.proposal.public_metadata(),
            }
        return {
            "iteration": self.iteration,
            "duration_ms": round(self.duration_ms, 3),
            "proposal": proposal_dict,
            "proposal_error": self.proposal_error,
            "patch_sha256": self.patch_sha256,
            "patch_artifact": self.patch_artifact,
            "apply_status": self.apply_status,
            "apply_error": self.apply_error,
            "changed_files": list(self.changed_files),
            "verification": self.verification.to_dict() if self.verification else None,
        }


@dataclass(frozen=True)
class RunOutput:
    """Paths and status returned by the local runner API."""

    task_id: str
    status: Status
    run_dir: Path
    evidence_path: Path
    report_path: Path
    iterations: tuple[IterationRecord, ...]
    outcome_reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status.value,
            "run_dir": str(self.run_dir),
            "evidence_path": str(self.evidence_path),
            "report_path": str(self.report_path),
            "iterations": len(self.iterations),
            "outcome_reason": self.outcome_reason,
        }
