"""Minimal Python API example for one offline fixture run."""

from __future__ import annotations

import json
from pathlib import Path

from practicum.runner import run_task

REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    output = run_task(
        REPO_ROOT / "fixtures" / "infra-config" / "k8s-service-selector-mismatch",
        out_root=REPO_ROOT / ".practicum" / "example-api",
    )
    print(
        json.dumps(
            {
                "task_id": output.task_id,
                "status": output.status.value,
                "iterations": len(output.iterations),
                "evidence": str(output.evidence_path),
                "report": str(output.report_path),
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
