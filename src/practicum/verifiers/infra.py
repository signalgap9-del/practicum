"""Composite independent verifier for infrastructure-configuration tasks."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from ..errors import TaskValidationError
from ..models import CheckResult, TaskSpec, VerificationResult
from ..safety import resolve_inside_workspace, validate_relative_path
from .dockerfile import dockerfile_structural_checks, evaluate_docker_expectation
from .github_actions import load_workflow, workflow_structural_checks
from .kubernetes import evaluate_kubernetes_expectation, manifest_structural_checks
from .opentofu import evaluate_tofu_expectation, tofu_structural_checks

_MISSING = object()


class Verifier(Protocol):
    """Verifier contract: judge a workspace; never mutate it."""

    name: str

    def verify(self, task: TaskSpec, workspace: Path) -> VerificationResult:
        """Return an evidence-producing judgement for the isolated workspace."""


def _strict_equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, Mapping):
        return set(left) == set(right) and all(_strict_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_strict_equal(a, b) for a, b in zip(left, right))
    return left == right


def _get_path(document: Any, path: list[Any]) -> Any:
    current = document
    for segment in path:
        if isinstance(current, Mapping):
            if segment not in current:
                return _MISSING
            current = current[segment]
        elif isinstance(current, list):
            if isinstance(segment, bool) or not isinstance(segment, int) or not 0 <= segment < len(current):
                return _MISSING
            current = current[segment]
        else:
            return _MISSING
    return current


def _path_inside(workspace: Path, rel: str) -> Path:
    rel = validate_relative_path(rel)
    return resolve_inside_workspace(workspace, rel, error_type=TaskValidationError)


class InfrastructureConfigVerifier:
    """Independent verifier for the first infrastructure repair solver pack.

    The verifier performs two layers of judgement:

    1. type-specific structural and lint checks derived only from the artifact
       format; and
    2. task-specific machine-readable expectations from ``verify.expectations``.

    It does not call the solver, inspect provider metadata, or trust any solver
    self-assessment.
    """

    name = "infra-config-verifier/v0.1"

    def _read_declared_files(self, task: TaskSpec, workspace: Path) -> tuple[list[CheckResult], dict[str, str]]:
        checks: list[CheckResult] = []
        texts: dict[str, str] = {}
        for rel in task.input_files:
            path = _path_inside(workspace, rel)
            exists = path.is_file() and not path.is_symlink()
            checks.append(
                CheckResult(
                    f"input.file_exists.{rel}",
                    exists,
                    f"declared input file {rel} is present" if exists else f"declared input file {rel} is missing or not a regular file",
                    evidence={"file": rel},
                )
            )
            if not exists:
                continue
            try:
                texts[rel] = path.read_text(encoding="utf-8")
                utf8_passed = True
                utf8_message = f"{rel} is valid UTF-8"
                utf8_error = None
            except UnicodeDecodeError as exc:
                utf8_passed = False
                utf8_message = f"{rel} is not valid UTF-8"
                utf8_error = str(exc)
            checks.append(
                CheckResult(
                    f"input.utf8.{rel}",
                    utf8_passed,
                    utf8_message,
                    evidence={"file": rel, "error": utf8_error},
                )
            )
        return checks, texts

    def _evaluate_text_expectation(
        self,
        expectation: Mapping[str, Any],
        texts: dict[str, str],
        workspace: Path,
    ) -> CheckResult:
        check_id = str(expectation["id"])
        check_type = expectation["type"]
        rel = expectation.get("file")
        if rel is None:
            raise TypeError(f"expectation {check_id!r} requires file")
        rel = validate_relative_path(rel)
        path = _path_inside(workspace, rel)
        if rel in texts:
            text = texts[rel]
        elif path.is_file() and not path.is_symlink():
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = None
        else:
            text = None

        if text is None:
            return CheckResult(check_id, False, f"cannot evaluate text expectation because {rel} is missing or not UTF-8")

        if check_type == "text_contains":
            needle = expectation.get("value")
            if not isinstance(needle, str) or not needle:
                raise ValueError(f"expectation {check_id!r} requires non-empty value")
            passed = needle in text
            requirement = f"contains {needle!r}"
        elif check_type == "text_not_contains":
            needle = expectation.get("value")
            if not isinstance(needle, str) or not needle:
                raise ValueError(f"expectation {check_id!r} requires non-empty value")
            passed = needle not in text
            requirement = f"does not contain {needle!r}"
        elif check_type == "regex":
            pattern = expectation.get("pattern")
            if not isinstance(pattern, str) or not pattern:
                raise ValueError(f"expectation {check_id!r} requires non-empty pattern")
            passed = re.search(pattern, text, flags=re.MULTILINE) is not None
            requirement = f"matches regex {pattern!r}"
        elif check_type == "regex_absent":
            pattern = expectation.get("pattern")
            if not isinstance(pattern, str) or not pattern:
                raise ValueError(f"expectation {check_id!r} requires non-empty pattern")
            passed = re.search(pattern, text, flags=re.MULTILINE) is None
            requirement = f"does not match regex {pattern!r}"
        else:
            raise ValueError(f"unsupported text expectation type {check_type!r}")

        return CheckResult(
            check_id,
            passed,
            f"{rel} {requirement}" if passed else f"{rel} failed requirement: {requirement}",
            evidence={"file": rel, "type": check_type},
        )

    def _evaluate_yaml_expectation(
        self,
        expectation: Mapping[str, Any],
        workspace: Path,
    ) -> CheckResult:
        check_id = str(expectation["id"])
        check_type = expectation["type"]
        rel = expectation.get("file")
        if not isinstance(rel, str):
            raise TypeError(f"expectation {check_id!r} requires file")
        rel = validate_relative_path(rel)
        path = _path_inside(workspace, rel)
        try:
            document = load_workflow(path.read_text(encoding="utf-8"))[0] if path.is_file() else None
        except (OSError, UnicodeDecodeError):
            document = None
        if document is None:
            return CheckResult(check_id, False, f"cannot evaluate YAML expectation because {rel} is missing or invalid")

        path_value = expectation.get("path")
        if not isinstance(path_value, list) or not path_value:
            raise ValueError(f"expectation {check_id!r} requires a non-empty path list")
        actual = _get_path(document, path_value)

        if check_type == "yaml_value":
            if "equals" in expectation:
                expected = expectation["equals"]
                passed = actual is not _MISSING and _strict_equal(actual, expected)
                requirement = f"equals {expected!r}"
            elif "pattern" in expectation:
                pattern = expectation["pattern"]
                if not isinstance(pattern, str):
                    raise ValueError(f"expectation {check_id!r} pattern must be a string")
                passed = isinstance(actual, str) and re.compile(pattern).fullmatch(actual) is not None
                requirement = f"matches {pattern!r}"
            else:
                passed = actual is not _MISSING
                requirement = "exists"
        elif check_type == "yaml_mapping_includes":
            entries = expectation.get("entries")
            if not isinstance(entries, Mapping) or not entries:
                raise ValueError(f"expectation {check_id!r} requires non-empty entries mapping")
            passed = isinstance(actual, Mapping) and all(
                key in actual and _strict_equal(actual[key], value) for key, value in entries.items()
            )
            requirement = f"includes mapping entries {dict(entries)!r}"
        else:
            raise ValueError(f"unsupported YAML expectation type {check_type!r}")

        return CheckResult(
            check_id,
            passed,
            f"YAML path {path_value!r} in {rel} {requirement}" if passed else f"YAML expectation failed: path {path_value!r} in {rel} must {requirement}",
            evidence={
                "file": rel,
                "path": path_value,
                "observed": None if actual is _MISSING else actual,
                "missing": actual is _MISSING,
            },
        )

    def verify(self, task: TaskSpec, workspace: Path) -> VerificationResult:
        if not workspace.is_dir():
            raise ValueError(f"workspace {workspace} is not a directory")

        checks, texts = self._read_declared_files(task, workspace)
        docker_instructions: dict[str, Any] = {}
        kubernetes_documents: list[Any] = []
        tofu_body: Any = None

        for rel, text in sorted(texts.items()):
            if task.kind == "github-actions":
                structural, _document = workflow_structural_checks(text, rel)
                checks.extend(structural)
            elif task.kind == "dockerfile":
                structural, instructions = dockerfile_structural_checks(text, rel)
                checks.extend(structural)
                docker_instructions[rel] = instructions
            elif task.kind == "kubernetes":
                structural, documents = manifest_structural_checks(text, rel)
                checks.extend(structural)
                kubernetes_documents.extend(documents)
            elif task.kind == "opentofu":
                structural, body = tofu_structural_checks(text, rel)
                checks.extend(structural)
                if tofu_body is None:
                    tofu_body = body
            else:
                raise TaskValidationError(f"unsupported task kind {task.kind!r}")

        for expectation in task.expectations:
            check_type = expectation.get("type")
            if check_type in {"text_contains", "text_not_contains", "regex", "regex_absent"}:
                checks.append(self._evaluate_text_expectation(expectation, texts, workspace))
            elif check_type in {"yaml_value", "yaml_mapping_includes"}:
                checks.append(self._evaluate_yaml_expectation(expectation, workspace))
            elif check_type in {"docker_instruction_present", "docker_instruction_absent"}:
                if task.kind != "dockerfile":
                    raise ValueError(f"expectation {expectation['id']!r} is not valid for kind {task.kind!r}")
                rel = expectation.get("file", task.input_files[0])
                instructions = docker_instructions.get(str(rel), [])
                checks.append(evaluate_docker_expectation(expectation, instructions))
            elif str(check_type).startswith("k8s_"):
                if task.kind != "kubernetes":
                    raise ValueError(f"expectation {expectation['id']!r} is not valid for kind {task.kind!r}")
                checks.append(evaluate_kubernetes_expectation(expectation, kubernetes_documents))
            elif str(check_type).startswith("tofu_"):
                if task.kind != "opentofu":
                    raise ValueError(f"expectation {expectation['id']!r} is not valid for kind {task.kind!r}")
                checks.append(evaluate_tofu_expectation(expectation, tofu_body))
            else:
                raise ValueError(f"unsupported expectation type {check_type!r}")

        passed = all(check.passed for check in checks if check.severity == "error")
        return VerificationResult(self.name, passed, tuple(checks), completed=True)
