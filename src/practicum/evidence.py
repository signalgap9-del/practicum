"""Evidence-bundle schema helpers and validation."""

from __future__ import annotations

import json
import platform
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from .errors import EvidenceError, TaskValidationError
from .hashing import sha256_file
from .safety import validate_relative_path

EVIDENCE_SCHEMA_VERSION = "practicum.evidence/v1alpha1"
REPLAY_SCHEMA_VERSION = "practicum.replay/v1alpha1"

_REQUIRED_EVIDENCE_KEYS = {
    "schema_version",
    "bundle_id",
    "created_at",
    "task",
    "input",
    "solver",
    "iterations",
    "verification",
    "outcome",
    "artifacts",
    "environment",
    "cost",
}


def environment_info() -> dict[str, Any]:
    """Return non-secret environment facts useful for replay diagnosis."""

    return {
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform_system": platform.system(),
        "platform_release": platform.release(),
        "os_name": platform.os.name,
        "practicum_version": "0.1.0",
    }


def artifact_manifest(run_dir: Path) -> list[dict[str, Any]]:
    """Hash every file below ``artifacts/`` using bundle-relative POSIX paths."""

    artifacts_root = run_dir / "artifacts"
    if not artifacts_root.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for path in sorted(artifacts_root.rglob("*")):
        if path.is_symlink():
            raise EvidenceError(f"artifact path {path.relative_to(run_dir).as_posix()!r} is a symlink")
        if path.is_dir():
            continue
        if not path.is_file():
            raise EvidenceError(f"artifact path {path.relative_to(run_dir).as_posix()!r} is not a regular file")
        rel = path.relative_to(run_dir).as_posix()
        entries.append(
            {
                "path": rel,
                "sha256": sha256_file(path),
                "size_bytes": path.stat().st_size,
            }
        )
    return entries


def cost_placeholder(total_usd: float | None, *, provider_name: str) -> dict[str, Any]:
    """Return the v0.1 cost model shape.

    Token fields are deliberately null unless a provider supplies real usage in
    proposal metadata.  There is no fabricated vendor pricing.
    """

    return {
        "model": "placeholder/v1",
        "currency": "USD",
        "total_usd": total_usd,
        "input_tokens": None,
        "output_tokens": None,
        "provider": provider_name,
        "pricing_version": None,
        "note": "v0.1 records provider-reported cost when available and otherwise leaves cost null; no vendor pricing is estimated",
    }


def write_json(path: Path, value: Mapping[str, Any]) -> None:
    from .hashing import canonical_json

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical_json(value, pretty=True), encoding="utf-8", newline="\n")


def load_evidence_bundle(reference: str | Path) -> tuple[Path, dict[str, Any]]:
    """Load an evidence bundle directory or explicit evidence.json path."""

    path = Path(reference)
    if path.is_dir():
        evidence_path = path / "evidence.json"
    else:
        evidence_path = path
    if not evidence_path.is_file():
        raise EvidenceError(f"evidence bundle {reference} does not contain evidence.json")
    try:
        decoded = json.loads(evidence_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"could not read evidence bundle {evidence_path}: {exc}") from exc
    if not isinstance(decoded, dict):
        raise EvidenceError("evidence.json must contain a JSON object")
    missing = sorted(_REQUIRED_EVIDENCE_KEYS - set(decoded))
    if missing:
        raise EvidenceError(f"evidence bundle is missing required keys: {', '.join(missing)}")
    if decoded.get("schema_version") != EVIDENCE_SCHEMA_VERSION:
        raise EvidenceError(
            f"unsupported evidence schema {decoded.get('schema_version')!r}; expected {EVIDENCE_SCHEMA_VERSION!r}"
        )
    return evidence_path.parent, decoded


def check_artifact_integrity(bundle_dir: Path, evidence: Mapping[str, Any]) -> dict[str, Any]:
    """Recompute artifact hashes listed in a bundle."""

    entries = evidence.get("artifacts")
    if not isinstance(entries, list):
        raise EvidenceError("evidence artifacts must be a list")
    failures: list[dict[str, Any]] = []
    checked = 0
    declared_paths: set[str] = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            failures.append({"index": index, "reason": "artifact entry is not an object"})
            continue
        try:
            rel = validate_relative_path(entry.get("path"))
        except TaskValidationError as exc:
            failures.append({"index": index, "reason": f"unsafe artifact path: {exc}"})
            continue
        if rel in declared_paths:
            failures.append({"path": rel, "reason": "artifact entry is duplicated"})
            continue
        declared_paths.add(rel)
        path = bundle_dir.joinpath(*PurePosixPath(rel).parts)
        if not path.is_file() or path.is_symlink():
            failures.append({"path": rel, "reason": "artifact missing or not a regular file"})
            continue
        checked += 1
        actual_hash = sha256_file(path)
        actual_size = path.stat().st_size
        if actual_hash != entry.get("sha256") or actual_size != entry.get("size_bytes"):
            failures.append(
                {
                    "path": rel,
                    "reason": "artifact hash or size mismatch",
                    "expected_sha256": entry.get("sha256"),
                    "actual_sha256": actual_hash,
                    "expected_size_bytes": entry.get("size_bytes"),
                    "actual_size_bytes": actual_size,
                }
            )

    artifacts_root = bundle_dir / "artifacts"
    actual_paths: set[str] = set()
    if artifacts_root.is_symlink() or (artifacts_root.exists() and not artifacts_root.is_dir()):
        failures.append({"path": "artifacts", "reason": "artifacts root is not a regular directory"})
    elif artifacts_root.is_dir():
        for path in sorted(artifacts_root.rglob("*")):
            rel = path.relative_to(bundle_dir).as_posix()
            if path.is_symlink():
                failures.append({"path": rel, "reason": "undeclared artifact symlink present"})
            elif path.is_file():
                actual_paths.add(rel)
            elif not path.is_dir():
                failures.append({"path": rel, "reason": "undeclared non-regular artifact present"})
    for rel in sorted(actual_paths - declared_paths):
        failures.append({"path": rel, "reason": "artifact present but not declared in evidence"})
    return {
        "passed": not failures,
        "checked_count": checked,
        "declared_count": len(entries),
        "failures": failures,
    }
