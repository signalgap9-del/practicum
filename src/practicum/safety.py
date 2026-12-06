"""Path-safety helpers shared by task loading and patch application."""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from .errors import PatchSafetyError, TaskValidationError

_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_WINDOWS_DEVICE_RE = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$", re.IGNORECASE)
_WINDOWS_FORBIDDEN_CHARS = set('<>:"|?*')


def validate_relative_path(value: object, *, error_type: type[Exception] = TaskValidationError) -> str:
    """Validate and return a portable POSIX-style relative path.

    Backslashes, control bytes, Windows drive/device names, alternate-data-stream
    colons, and non-portable shell wildcard characters are rejected deliberately.
    The result is a conservative portable subset rather than every legal POSIX
    filename.  That is intentional for machine-generated repair patches.
    """

    if not isinstance(value, str) or not value.strip():
        raise error_type("path must be a non-empty string")
    if value != value.strip():
        raise error_type(f"path {value!r} has leading or trailing whitespace")
    if "\\" in value:
        raise error_type(f"path {value!r} must use forward slashes")
    if "\x00" in value or any(ord(char) < 32 for char in value):
        raise error_type("path contains a control byte")
    if any(char in _WINDOWS_FORBIDDEN_CHARS for char in value):
        raise error_type(f"path {value!r} contains a non-portable or Windows-reserved character")
    if value.startswith("/") or _WINDOWS_DRIVE_RE.match(value):
        raise error_type(f"path {value!r} must be relative")
    pure = PurePosixPath(value)
    if not pure.parts or pure.parts == (".",):
        raise error_type("path must name a file below the root")
    if any(part in {"", ".", ".."} for part in pure.parts):
        raise error_type(f"path {value!r} contains an unsafe or empty path component")
    for part in pure.parts:
        if part.endswith((".", " ")):
            raise error_type(f"path component {part!r} ends in a non-portable dot or space")
        device_stem = part.split(".", 1)[0]
        if _WINDOWS_DEVICE_RE.fullmatch(device_stem):
            raise error_type(f"path component {part!r} is a reserved Windows device name")
    return pure.as_posix()


def resolve_inside_workspace(
    root: Path,
    relative_path: str,
    *,
    error_type: type[Exception] = PatchSafetyError,
) -> Path:
    """Resolve a target below a root, rejecting traversal and symlink components."""

    rel = validate_relative_path(relative_path, error_type=error_type)
    root_resolved = root.resolve(strict=True)
    candidate = root_resolved.joinpath(*PurePosixPath(rel).parts)
    resolved = candidate.resolve(strict=False)
    try:
        resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise error_type(f"path {rel!r} escapes its declared root") from exc

    # resolve(strict=False) already resolves existing symlink components on
    # normal platforms.  The explicit checks below fail loudly on platforms or
    # filesystems where resolution is incomplete and make the policy visible.
    current = root_resolved
    for part in PurePosixPath(rel).parts:
        current = current / part
        if current.exists() and current.is_symlink():
            raise error_type(f"path {rel!r} traverses a symlink")
    return resolved


def safe_task_slug(task_id: str) -> str:
    """Return a conservative filename slug for a task identifier."""

    slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", task_id).strip("-.")
    return slug or "task"
