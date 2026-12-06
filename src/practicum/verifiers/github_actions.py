"""GitHub Actions workflow shape validation."""

from __future__ import annotations

from typing import Any

from ..models import CheckResult
from ..yamlutil import load_yaml


def load_workflow(text: str) -> tuple[Any, str | None]:
    """Parse a workflow without treating the key ``on`` as a boolean."""

    try:
        return load_yaml(text), None
    except ValueError as exc:
        return None, str(exc)


def workflow_structural_checks(text: str, rel: str) -> tuple[list[CheckResult], Any]:
    """Validate YAML shape and required GitHub Actions keys."""

    document, parse_error = load_workflow(text)
    checks: list[CheckResult] = []
    parse_passed = parse_error is None
    checks.append(
        CheckResult(
            "structure.github_actions.yaml_parse",
            parse_passed,
            "workflow YAML parsed" if parse_passed else f"workflow YAML did not parse: {parse_error}",
            evidence={"file": rel},
        )
    )
    if not parse_passed:
        return checks, None

    root_mapping = isinstance(document, dict)
    checks.append(
        CheckResult(
            "structure.github_actions.root_mapping",
            root_mapping,
            "workflow root is a mapping" if root_mapping else "workflow root must be a mapping",
            evidence={"file": rel, "actual_type": type(document).__name__},
        )
    )
    if not root_mapping:
        return checks, document

    required = {"name", "on", "jobs"}
    missing = sorted(required - set(document))
    checks.append(
        CheckResult(
            "structure.github_actions.required_top_level_keys",
            not missing,
            "workflow has name, on, and jobs" if not missing else "workflow is missing required top-level keys",
            evidence={"file": rel, "missing": missing},
        )
    )

    jobs = document.get("jobs")
    job_shape_errors: list[str] = []
    if not isinstance(jobs, dict) or not jobs:
        job_shape_errors.append("jobs must be a non-empty mapping")
    else:
        for job_id, job in sorted(jobs.items()):
            if not isinstance(job, dict):
                job_shape_errors.append(f"job {job_id!r} must be a mapping")
                continue
            if "runs-on" not in job:
                job_shape_errors.append(f"job {job_id!r} is missing runs-on")
            steps = job.get("steps")
            if not isinstance(steps, list) or not steps:
                job_shape_errors.append(f"job {job_id!r} must contain a non-empty steps list")
            elif not all(isinstance(step, dict) for step in steps):
                job_shape_errors.append(f"job {job_id!r} steps must all be mappings")
    checks.append(
        CheckResult(
            "structure.github_actions.job_shape",
            not job_shape_errors,
            "jobs have runs-on and mapping steps" if not job_shape_errors else "; ".join(job_shape_errors),
            evidence={"file": rel, "errors": job_shape_errors},
        )
    )
    return checks, document
