"""Solver-provider interface and provider-visible execution context."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from ..models import PatchProposal, SolverTask
from ..safety import resolve_inside_workspace


@dataclass(frozen=True)
class SolverContext:
    """Information a provider may use for one repair iteration.

    ``workspace`` is an isolated copy of fixture inputs.  Providers may read it
    but must return a unified diff rather than writing files directly.  Direct
    writes are outside the provider contract and are not needed by the runner.
    """

    task: SolverTask
    workspace: Path
    iteration: int
    max_iterations: int
    verifier_feedback: tuple[str, ...] = ()

    def read_file(self, relative_path: str) -> str:
        path = resolve_inside_workspace(self.workspace, relative_path)
        if not path.is_file() or path.is_symlink():
            raise FileNotFoundError(f"workspace file {relative_path!r} does not exist")
        return path.read_text(encoding="utf-8")

    def read_task_files(self) -> Mapping[str, str]:
        return {rel: self.read_file(rel) for rel in self.task.input_files}


class SolverProvider(ABC):
    """Provider contract: propose a patch; never decide correctness."""

    name: str

    @abstractmethod
    def propose(self, context: SolverContext) -> PatchProposal:
        """Return one unified-diff proposal for the current isolated state."""
