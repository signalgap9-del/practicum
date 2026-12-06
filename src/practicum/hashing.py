"""Canonical file-set hashing and JSON serialization helpers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Any

from .errors import TaskValidationError


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_regular_files(root: Path, *, purpose: str = "file set") -> list[str]:
    """Return sorted regular files below root, rejecting symlinks and special files."""

    if root.is_symlink():
        raise TaskValidationError(f"{purpose} directory {root} must not be a symlink")
    if not root.is_dir():
        raise TaskValidationError(f"{purpose} directory {root} does not exist or is not a directory")
    files: list[str] = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise TaskValidationError(f"{purpose} contains symlink {rel!r}, which is not supported")
        if path.is_file():
            files.append(rel)
        elif not path.is_dir():
            raise TaskValidationError(f"{purpose} contains non-regular file {rel!r}")
    return files


def file_manifest(root: Path) -> list[dict[str, Any]]:
    """Return a sorted manifest with path, size, and SHA-256 for every regular file."""

    manifest: list[dict[str, Any]] = []
    for rel in scan_regular_files(root):
        path = root.joinpath(*PurePosixPath(rel).parts)
        manifest.append(
            {
                "path": rel,
                "sha256": sha256_file(path),
                "size_bytes": path.stat().st_size,
            }
        )
    return manifest


def hash_manifest(manifest: list[dict[str, Any]]) -> str:
    """Hash a file manifest in canonical order.

    Algorithm: for each sorted path, update SHA-256 with the UTF-8 path, NUL,
    decimal size, NUL, and then the raw bytes of that file's SHA-256 digest.
    This binds names, sizes, and contents without depending on filesystem
    timestamps or platform-specific metadata.
    """

    digest = hashlib.sha256()
    for entry in sorted(manifest, key=lambda item: item["path"]):
        digest.update(entry["path"].encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(entry["size_bytes"]).encode("ascii"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(entry["sha256"]))
    return digest.hexdigest()


def hash_directory(root: Path) -> tuple[str, list[dict[str, Any]]]:
    """Return ``(fileset_hash, manifest)`` for a directory."""

    manifest = file_manifest(root)
    return hash_manifest(manifest), manifest


def canonical_json(value: Any, *, pretty: bool = True) -> str:
    """Serialize JSON with finite-number checking and stable key ordering."""

    if pretty:
        return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n"
