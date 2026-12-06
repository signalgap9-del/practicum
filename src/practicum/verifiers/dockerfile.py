"""Small Dockerfile parser and lint-oriented structural checks."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..models import CheckResult

_KNOWN_INSTRUCTIONS = {
    "ADD",
    "ARG",
    "CMD",
    "COPY",
    "ENTRYPOINT",
    "ENV",
    "EXPOSE",
    "FROM",
    "HEALTHCHECK",
    "LABEL",
    "MAINTAINER",
    "ONBUILD",
    "RUN",
    "SHELL",
    "STOPSIGNAL",
    "USER",
    "VOLUME",
    "WORKDIR",
}


@dataclass(frozen=True)
class DockerfileInstruction:
    instruction: str
    arguments: str
    line_number: int
    raw: str


def parse_dockerfile(text: str) -> tuple[list[DockerfileInstruction], list[str]]:
    """Parse instructions and line continuations without executing anything."""

    instructions: list[DockerfileInstruction] = []
    errors: list[str] = []
    logical = ""
    logical_start = 0

    def finish(line_number: int) -> None:
        nonlocal logical
        stripped = logical.strip()
        logical = ""
        if not stripped:
            return
        match = re.match(r"^([A-Za-z]+)(?:\s+(.*))?$", stripped, re.DOTALL)
        if not match:
            errors.append(f"line {line_number}: malformed instruction")
            return
        instruction = match.group(1).upper()
        arguments = (match.group(2) or "").strip()
        if instruction not in _KNOWN_INSTRUCTIONS:
            errors.append(f"line {line_number}: unknown instruction {instruction!r}")
        instructions.append(DockerfileInstruction(instruction, arguments, logical_start, stripped))

    for line_number, original in enumerate(text.splitlines(), start=1):
        stripped = original.strip()
        if not logical and (not stripped or stripped.startswith("#")):
            continue
        if not logical:
            logical_start = line_number
        if stripped.endswith("\\"):
            logical += stripped[:-1] + " "
            continue
        logical += stripped
        finish(line_number)
    if logical:
        errors.append(f"line {logical_start}: line continuation reaches end of file")
        finish(logical_start)
    return instructions, errors


def image_uses_latest(image: str) -> bool:
    """Return whether an image reference relies on implicit or explicit latest."""

    image = image.strip()
    if not image or image.upper() == "SCRATCH" or "@" in image:
        return False
    last_component = image.rsplit("/", 1)[-1]
    if ":" not in last_component:
        return True
    return last_component.rsplit(":", 1)[-1] == "latest"


def _is_nonroot_user(arguments: str) -> bool:
    user = arguments.strip().split(":", 1)[0]
    return bool(user) and user not in {"0", "root"}


def dockerfile_structural_checks(text: str, rel: str) -> tuple[list[CheckResult], list[DockerfileInstruction]]:
    """Return parse/required-instruction/basic-lint checks for one Dockerfile."""

    instructions, errors = parse_dockerfile(text)
    checks: list[CheckResult] = []
    parse_passed = not errors
    checks.append(
        CheckResult(
            "structure.dockerfile.parse",
            parse_passed,
            "Dockerfile instructions parsed" if parse_passed else "; ".join(errors),
            evidence={"file": rel, "errors": errors},
        )
    )

    first_is_from = bool(instructions) and instructions[0].instruction == "FROM"
    checks.append(
        CheckResult(
            "structure.dockerfile.first_instruction_from",
            first_is_from,
            "first instruction is FROM" if first_is_from else "the first instruction must be FROM",
            evidence={"file": rel},
        )
    )

    has_execution = any(item.instruction in {"CMD", "ENTRYPOINT"} for item in instructions)
    checks.append(
        CheckResult(
            "structure.dockerfile.execution_instruction",
            has_execution,
            "CMD or ENTRYPOINT is present" if has_execution else "Dockerfile requires CMD or ENTRYPOINT",
            evidence={"file": rel},
        )
    )

    latest_lines = [
        item.line_number
        for item in instructions
        if item.instruction == "FROM" and image_uses_latest(item.arguments.split()[0] if item.arguments else "")
    ]
    checks.append(
        CheckResult(
            "lint.dockerfile.no_latest_base_image",
            not latest_lines,
            "no base image uses implicit or explicit latest" if not latest_lines else "base image uses latest or no tag",
            evidence={"file": rel, "lines": latest_lines},
        )
    )

    add_lines = [item.line_number for item in instructions if item.instruction == "ADD"]
    checks.append(
        CheckResult(
            "lint.dockerfile.no_add_instruction",
            not add_lines,
            "ADD is not used" if not add_lines else "use COPY rather than ADD for local build-context files",
            evidence={"file": rel, "lines": add_lines},
        )
    )

    users = [item for item in instructions if item.instruction == "USER"]
    nonroot = bool(users) and _is_nonroot_user(users[-1].arguments)
    checks.append(
        CheckResult(
            "lint.dockerfile.nonroot_user",
            nonroot,
            "final USER is a named non-root user" if nonroot else "final USER is missing, root, or numeric zero",
            evidence={"file": rel, "user": users[-1].arguments if users else None},
        )
    )
    return checks, instructions


def evaluate_docker_expectation(
    expectation: Mapping[str, Any],
    instructions: list[DockerfileInstruction],
) -> CheckResult:
    """Evaluate a Dockerfile-specific machine-readable expectation."""

    check_id = str(expectation["id"])
    check_type = expectation["type"]
    instruction = str(expectation.get("instruction", "")).upper()
    matching = [item for item in instructions if item.instruction == instruction]

    if check_type == "docker_instruction_present":
        if not instruction:
            raise ValueError(f"expectation {check_id!r} requires instruction")
        pattern = expectation.get("argument_pattern")
        min_count = expectation.get("min_count", 1)
        if isinstance(min_count, bool) or not isinstance(min_count, int) or min_count < 1:
            raise ValueError(f"expectation {check_id!r} min_count must be a positive integer")
        if pattern is not None:
            if not isinstance(pattern, str):
                raise ValueError(f"expectation {check_id!r} argument_pattern must be a string")
            regex = re.compile(pattern)
            matching = [item for item in matching if regex.fullmatch(item.arguments)]
        passed = len(matching) >= min_count
        return CheckResult(
            check_id,
            passed,
            f"{instruction} instruction requirement satisfied" if passed else f"required {instruction} instruction is missing or does not match",
            evidence={
                "instruction": instruction,
                "argument_pattern": pattern,
                "matches": [item.raw for item in matching],
            },
        )

    if check_type == "docker_instruction_absent":
        if not instruction:
            raise ValueError(f"expectation {check_id!r} requires instruction")
        passed = not matching
        return CheckResult(
            check_id,
            passed,
            f"{instruction} is absent" if passed else f"forbidden instruction {instruction} is present",
            evidence={"instruction": instruction, "matches": [item.raw for item in matching]},
        )

    raise ValueError(f"unsupported Dockerfile expectation type {check_type!r}")
