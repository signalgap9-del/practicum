"""Exception hierarchy for Practicum."""

from __future__ import annotations


class PracticumError(Exception):
    """Base class for expected, user-actionable Practicum errors."""


class TaskValidationError(PracticumError, ValueError):
    """A task fixture does not satisfy the task schema or filesystem contract."""


class ProviderError(PracticumError):
    """A solver provider could not produce a usable proposal."""


class PatchError(PracticumError, ValueError):
    """Base class for patch parsing and application failures."""


class PatchSyntaxError(PatchError):
    """A unified diff is malformed or uses an unsupported patch feature."""


class PatchSafetyError(PatchError):
    """A patch attempts to cross the workspace safety boundary."""


class PatchApplyError(PatchError):
    """A syntactically valid patch does not apply to the isolated workspace."""


class EvidenceError(PracticumError, ValueError):
    """An evidence bundle is malformed or internally inconsistent."""


class ReplayError(PracticumError):
    """An evidence bundle cannot be replayed."""


class LoopContaminationError(PracticumError, ValueError):
    """Training and evaluation data overlap at task granularity."""
