"""Typed public API for cross-agent and programmatic use."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from .models import VerificationResult
from .task import load_task
from .verifiers.infra import InfrastructureConfigVerifier, Verifier

InspectionRole = Literal["solver", "author", "verifier"]


@dataclass(frozen=True)
class TaskInspection:
    """Role-scoped machine-readable view of one task fixture."""

    task_id: str
    kind: str
    role: InspectionRole
    input_root: str
    input_files: tuple[str, ...]
    view: dict[str, Any]
    oracle_expectations_included: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "practicum.task-inspection/v1alpha1",
            "task_id": self.task_id,
            "kind": self.kind,
            "role": self.role,
            "input_root": self.input_root,
            "input_files": list(self.input_files),
            "oracle_expectations_included": self.oracle_expectations_included,
            "view": self.view,
        }


@dataclass(frozen=True)
class TaskValidation:
    """Validation summary for a task fixture."""

    task_id: str
    kind: str
    input_file_count: int
    expectation_count: int
    max_iterations: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "practicum.task-validation/v1alpha1",
            "valid": True,
            "task_id": self.task_id,
            "kind": self.kind,
            "input_file_count": self.input_file_count,
            "expectation_count": self.expectation_count,
            "max_iterations": self.max_iterations,
        }


def inspect_task(reference: str | Path, *, role: InspectionRole = "solver") -> TaskInspection:
    """Return a role-scoped task view for an external solver, author, or verifier.

    Role separation is protocol hygiene, not a sandbox. A solver-role view omits
    verifier expectations, but a process that can read the original fixture can
    still read ``task.yaml`` directly. Hosts that need evaluation isolation must
    mount only solver-visible inputs into the solver environment.
    """

    if role not in {"solver", "author", "verifier"}:
        raise ValueError("role must be one of: solver, author, verifier")
    task = load_task(reference)
    if task.source_dir is None:
        raise ValueError("inspect_task requires a filesystem-backed task fixture")
    if role == "solver":
        view = task.solver_view().to_dict()
        oracle_included = False
    else:
        view = task.to_dict()
        oracle_included = True
    return TaskInspection(
        task_id=task.task_id,
        kind=task.kind,
        role=role,
        input_root=str((task.source_dir / "input").resolve()),
        input_files=task.input_files,
        view=view,
        oracle_expectations_included=oracle_included,
    )


def validate_task(reference: str | Path) -> TaskValidation:
    """Load and validate a task fixture, returning a typed validation summary."""

    task = load_task(reference)
    return TaskValidation(
        task_id=task.task_id,
        kind=task.kind,
        input_file_count=len(task.input_files),
        expectation_count=len(task.expectations),
        max_iterations=task.max_iterations,
    )


def verify_workspace(
    task_reference: str | Path,
    workspace: str | Path,
    *,
    verifier: Verifier | None = None,
) -> VerificationResult:
    """Independently verify a caller-supplied copied workspace.

    This function never invokes a solver, mutates the workspace, or treats the
    task fixture's original input directory as privileged. The caller controls
    how the candidate workspace was produced.
    """

    task = load_task(task_reference)
    workspace_path = Path(workspace)
    if workspace_path.is_symlink():
        raise ValueError(f"workspace {workspace_path} must not be a symlink")
    if not workspace_path.is_dir():
        raise ValueError(f"workspace {workspace_path} does not exist or is not a directory")
    active_verifier = verifier or InfrastructureConfigVerifier()
    return active_verifier.verify(task, workspace_path)
