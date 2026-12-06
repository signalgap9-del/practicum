"""Narrow backend ports for the training loop.

Design rules (docs/training-loop-architecture.md): one small Protocol per
backend type, no plugin framework, offline-first mock defaults, and a single
OpenAI-compatible serving adapter that covers vllm/sglang/RunPod/Modal.
Real backends are lazily imported inside factory functions so the core
package keeps zero heavyweight dependencies.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float


@dataclass(frozen=True)
class CheckpointRef:
    """Content-addressed reference to a trained checkpoint.

    uri is backend-specific (local path, run id, cloud artifact). digest pins
    provenance so training claims stay replayable.
    """

    uri: str
    digest: str
    base_model: str
    dataset_digest: str


@dataclass(frozen=True)
class EvalReport:
    suite: str
    scores: Mapping[str, float]
    passed: bool
    sample_count: int
    report_digest: str
    details: Mapping[str, Any] = field(default_factory=dict)


class SandboxBackend(Protocol):
    """Isolated execution of generated commands. No vendor marriage."""

    def execute(
        self,
        argv: Sequence[str],
        *,
        workdir: str,
        timeout_s: int,
        env: Mapping[str, str] | None = None,
    ) -> ExecResult: ...


class TrainingBackend(Protocol):
    """Dataset in, content-addressed checkpoint out."""

    def train(
        self,
        *,
        dataset_path: str,
        base_model: str,
        config: Mapping[str, Any],
    ) -> CheckpointRef: ...


class EvalBackend(Protocol):
    """Endpoint + golden suite in, regression-gated report out."""

    def evaluate(
        self,
        *,
        endpoint: str,
        suite_path: str,
        config: Mapping[str, Any],
    ) -> EvalReport: ...


class ServingBackend(Protocol):
    """Checkpoint in, OpenAI-compatible endpoint out.

    One adapter covers vllm, sglang, RunPod, Modal, Together — provider
    differences live in config, not code.
    """

    def serve(self, checkpoint: CheckpointRef, *, config: Mapping[str, Any]) -> str:
        """Start serving and return the OpenAI-compatible base URL."""

    def shutdown(self) -> None: ...
