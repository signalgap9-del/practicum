"""Human-readable Markdown report rendering."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

_PATCH_REPORT_LIMIT = 30_000


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", "<br>")


def _status_sentence(status: str) -> str:
    return {
        "solved": "Every applicable independent verifier check passed.",
        "partially_solved": "Verification completed with some, but not all, required checks passing.",
        "verifier_failed": "No correctness credit was granted: zero checks passed or verification did not complete.",
        "blocked": "No independently verifiable candidate was produced.",
        "unsafe_rejected": "A proposal crossed the workspace safety boundary and the run halted.",
    }.get(status, "Unknown status.")


def render_run_report(evidence: Mapping[str, Any]) -> str:
    """Render one evidence bundle as a concise Markdown report."""

    task = evidence.get("task", {})
    outcome = evidence.get("outcome", {})
    verification = evidence.get("verification") or {}
    cost = evidence.get("cost", {})
    status = str(outcome.get("status", "unknown"))
    lines = [
        f"# Practicum report: {task.get('id', '<unknown>')}",
        "",
        f"- **Status:** `{status}`",
        f"- **Outcome reason:** {outcome.get('reason', '<missing>')}",
        f"- **Task kind:** `{task.get('kind', '<unknown>')}`",
        f"- **Iterations used:** {outcome.get('iterations_used', '<missing>')}",
        f"- **Input SHA-256:** `{evidence.get('input', {}).get('sha256', '<missing>')}`",
        f"- **Cost accounting:** {cost.get('note', '<missing>')}",
        "",
        _status_sentence(status),
        "",
        "## Task",
        "",
        str(task.get("title", "")),
        "",
        str(task.get("summary", "")),
        "",
        "## Verification summary",
        "",
    ]

    if verification:
        lines.extend(
            [
                f"- Verifier: `{verification.get('verifier', '<unknown>')}`",
                f"- Completed: `{verification.get('completed', False)}`",
                f"- Required checks passed: `{verification.get('passed_checks', 0)}/{verification.get('required_checks', 0)}`",
                f"- Score: `{verification.get('score', 0)}`",
                "",
                "| Check | Result | Message |",
                "|---|---:|---|",
            ]
        )
        for check in verification.get("checks", []):
            lines.append(
                f"| `{_cell(check.get('id'))}` | {'PASS' if check.get('passed') else 'FAIL'} | {_cell(check.get('message'))} |"
            )
    else:
        lines.append("No verification result was produced.")

    lines.extend(["", "## Iterations", ""])
    for iteration in evidence.get("iterations", []):
        lines.extend(
            [
                f"### Iteration {iteration.get('iteration')}",
                "",
                f"- Apply status: `{iteration.get('apply_status')}`",
                f"- Patch SHA-256: `{iteration.get('patch_sha256')}`",
                f"- Duration: `{iteration.get('duration_ms')} ms`",
            ]
        )
        proposal = iteration.get("proposal") or {}
        if proposal:
            lines.append(f"- Provider rationale: {proposal.get('rationale')}")
        if iteration.get("apply_error"):
            lines.append(f"- Apply error: `{iteration.get('apply_error')}`")
        if iteration.get("proposal_error"):
            lines.append(f"- Proposal error: `{iteration.get('proposal_error')}`")
        verification_iteration = iteration.get("verification") or {}
        if verification_iteration:
            lines.append(
                f"- Verification after iteration: `{verification_iteration.get('passed_checks', 0)}/{verification_iteration.get('required_checks', 0)}` checks passed"
            )
        patch = iteration.get("patch_unified_diff")
        if patch:
            lines.extend(["", "```diff"])
            if len(patch) > _PATCH_REPORT_LIMIT:
                lines.append(patch[:_PATCH_REPORT_LIMIT])
                lines.append(f"\n# patch truncated in report after {_PATCH_REPORT_LIMIT} characters; see patch artifact")
            else:
                lines.append(patch.rstrip("\n"))
            lines.extend(["```", ""])
        else:
            lines.append("")

    lines.extend(["## Artifacts", "", "| Path | SHA-256 | Bytes |", "|---|---|---:|"])
    for artifact in evidence.get("artifacts", []):
        lines.append(
            f"| `{_cell(artifact.get('path'))}` | `{artifact.get('sha256')}` | {artifact.get('size_bytes')} |"
        )

    lines.extend(
        [
            "",
            "## Replay",
            "",
            "```bash",
            "practicum replay /path/to/this/evidence-bundle",
            "```",
            "",
            "Replay reconstructs the embedded task specification and final artifact files; it does not invoke the original solver or provider.",
            "",
        ]
    )
    return "\n".join(lines)


def render_suite_report(results: Iterable[Mapping[str, Any]], *, suite_path: str) -> str:
    """Render a suite-level Markdown summary without inventing benchmark metrics."""

    rows = list(results)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    lines = [
        "# Practicum suite report",
        "",
        f"Suite: `{suite_path}`",
        "",
        "This is a fixture regression report, not a benchmark leaderboard or a claim of production readiness.",
        "",
        "| Status | Count |",
        "|---|---:|",
    ]
    for status in sorted(counts):
        lines.append(f"| `{status}` | {counts[status]} |")
    lines.extend(["", "| Task | Status | Iterations | Evidence |", "|---|---|---:|---|"])
    for row in rows:
        lines.append(
            f"| `{_cell(row['task_id'])}` | `{row['status']}` | {row['iterations']} | `{_cell(row['evidence_path'])}` |"
        )
    lines.append("")
    return "\n".join(lines)
