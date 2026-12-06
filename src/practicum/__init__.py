"""Practicum: solver-building harness with independent evidence."""

from .api import (
    TaskInspection,
    TaskValidation,
    inspect_task,
    validate_task,
    verify_workspace,
)
from .replay import replay_bundle
from .runner import run_suite, run_task

__version__ = "0.1.0"

__all__ = [
    "TaskInspection",
    "TaskValidation",
    "__version__",
    "inspect_task",
    "replay_bundle",
    "run_suite",
    "run_task",
    "validate_task",
    "verify_workspace",
]
