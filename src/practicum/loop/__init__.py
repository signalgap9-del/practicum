"""Training-loop extension: narrow backend ports and offline-first mocks."""

from practicum.loop.ports import (
    CheckpointRef,
    EvalBackend,
    EvalReport,
    ExecResult,
    SandboxBackend,
    ServingBackend,
    TrainingBackend,
)

__all__ = [
    "CheckpointRef",
    "EvalBackend",
    "EvalReport",
    "ExecResult",
    "SandboxBackend",
    "ServingBackend",
    "TrainingBackend",
]
