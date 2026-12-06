"""Task-fixture loading and validation."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .errors import TaskValidationError
from .models import TaskSpec
from .safety import resolve_inside_workspace, validate_relative_path
from .yamlutil import load_yaml

TASK_SCHEMA_VERSION = "practicum.task/v1alpha1"
SUPPORTED_KINDS = {"github-actions", "dockerfile", "kubernetes", "opentofu"}
_TASK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,80}$")


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TaskValidationError(f"{name} must be a mapping")
    return value


def _string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TaskValidationError(f"{name} must be a non-empty string")
    return value.strip()


def validate_task_mapping(raw: Mapping[str, Any], *, source_dir: Path | None, validate_files: bool) -> TaskSpec:
    """Validate a decoded task mapping and return a typed specification."""

    schema_version = _string(raw.get("schema_version"), "schema_version")
    if schema_version != TASK_SCHEMA_VERSION:
        raise TaskValidationError(
            f"unsupported schema_version {schema_version!r}; expected {TASK_SCHEMA_VERSION!r}"
        )

    task_id = _string(raw.get("id"), "id")
    if not _TASK_ID_RE.fullmatch(task_id):
        raise TaskValidationError(
            "id must be 2-81 lowercase characters using letters, digits, dots, or hyphens"
        )

    kind = _string(raw.get("kind"), "kind")
    if kind not in SUPPORTED_KINDS:
        raise TaskValidationError(f"kind {kind!r} is not one of {sorted(SUPPORTED_KINDS)}")

    title = _string(raw.get("title"), "title")
    summary = _string(raw.get("summary"), "summary")

    input_section = _mapping(raw.get("input"), "input")
    input_directory = input_section.get("directory", "input")
    if input_directory != "input":
        raise TaskValidationError("input.directory must currently be exactly 'input'")
    input_files_raw = input_section.get("files")
    if not isinstance(input_files_raw, list) or not input_files_raw:
        raise TaskValidationError("input.files must be a non-empty list")
    input_files = tuple(validate_relative_path(item) for item in input_files_raw)
    if len(input_files) != len(set(input_files)):
        raise TaskValidationError("input.files contains duplicate paths")

    goal = dict(_mapping(raw.get("goal"), "goal"))
    if "summary" not in goal or not isinstance(goal.get("summary"), str) or not goal["summary"].strip():
        raise TaskValidationError("goal.summary must be a non-empty string")
    desired = goal.get("desired", {})
    if not isinstance(desired, Mapping):
        raise TaskValidationError("goal.desired must be a mapping when present")

    solver_section = _mapping(raw.get("solver", {}), "solver")
    max_iterations = solver_section.get("max_iterations", 3)
    if isinstance(max_iterations, bool) or not isinstance(max_iterations, int) or not 1 <= max_iterations <= 10:
        raise TaskValidationError("solver.max_iterations must be an integer in [1, 10]")

    verify = _mapping(raw.get("verify"), "verify")
    expectations_raw = verify.get("expectations")
    if not isinstance(expectations_raw, list) or not expectations_raw:
        raise TaskValidationError("verify.expectations must be a non-empty list")
    expectations: list[Mapping[str, Any]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(expectations_raw, start=1):
        expectation = dict(_mapping(item, f"verify.expectations[{index}]"))
        check_type = expectation.get("type")
        check_id = expectation.get("id")
        if not isinstance(check_type, str) or not check_type.strip():
            raise TaskValidationError(f"verify.expectations[{index}].type must be a non-empty string")
        if not isinstance(check_id, str) or not check_id.strip():
            raise TaskValidationError(f"verify.expectations[{index}].id must be a non-empty string")
        if check_id in seen_ids:
            raise TaskValidationError(f"duplicate expectation id {check_id!r}")
        seen_ids.add(check_id)
        expectations.append(expectation)

    explanation = raw.get("explanation")
    explanation_file = raw.get("explanation_file")
    if explanation is not None and explanation_file is not None:
        raise TaskValidationError("use either explanation or explanation_file, not both")
    if explanation_file is not None:
        if source_dir is None:
            raise TaskValidationError("explanation_file cannot be resolved for an embedded task spec")
        explanation_rel = validate_relative_path(explanation_file)
        explanation_path = resolve_inside_workspace(source_dir, explanation_rel, error_type=TaskValidationError)
        if not explanation_path.is_file():
            raise TaskValidationError(f"explanation file {explanation_rel!r} does not exist")
        explanation_text = explanation_path.read_text(encoding="utf-8")
    elif isinstance(explanation, str) and explanation.strip():
        explanation_text = explanation.strip() + "\n"
    else:
        raise TaskValidationError("task requires explanation or explanation_file")

    metadata = raw.get("metadata", {})
    if not isinstance(metadata, Mapping):
        raise TaskValidationError("metadata must be a mapping")

    if validate_files:
        if source_dir is None:
            raise TaskValidationError("validate_files requires source_dir")
        input_root = source_dir / "input"
        if input_root.is_symlink():
            raise TaskValidationError("input directory must not be a symlink")
        if not input_root.is_dir():
            raise TaskValidationError("input directory does not exist or is not a directory")
        for rel in input_files:
            path = resolve_inside_workspace(input_root, rel, error_type=TaskValidationError)
            if path.is_symlink():
                raise TaskValidationError(f"input file {rel!r} is a symlink")
            if not path.is_file():
                raise TaskValidationError(f"input file {rel!r} does not exist or is not a regular file")

    return TaskSpec(
        schema_version=schema_version,
        task_id=task_id,
        kind=kind,
        title=title,
        summary=summary,
        input_files=input_files,
        goal=goal,
        expectations=tuple(expectations),
        max_iterations=max_iterations,
        explanation=explanation_text,
        metadata=dict(metadata),
        source_dir=source_dir,
    )


def load_task(reference: str | Path) -> TaskSpec:
    """Load a task directory or an explicit ``task.yaml`` file."""

    path = Path(reference)
    if path.is_dir():
        path = path / "task.yaml"
    if not path.is_file():
        raise TaskValidationError(f"task file {path} does not exist")
    try:
        decoded = load_yaml(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TaskValidationError(f"could not parse task file {path}: {exc}") from exc
    if not isinstance(decoded, Mapping):
        raise TaskValidationError(f"task file {path} must contain a mapping")
    return validate_task_mapping(decoded, source_dir=path.parent, validate_files=True)


def task_from_evidence(raw: Mapping[str, Any]) -> TaskSpec:
    """Reconstruct a task specification embedded in an evidence bundle."""

    return validate_task_mapping(raw, source_dir=None, validate_files=False)
