"""Split a fixture suite into train/evidence tasks and a held-out golden suite.

The contamination defense is only as strong as the split.  This mechanizes
the manual step in the runbook: copies ``--golden-count`` tasks (sorted order,
deterministic) into the golden directory, prints the split manifest with
task ids, and refuses overlapping destinations.  Run it BEFORE generating
training evidence — everything not golden is fair game for solver runs.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="deterministic train/golden split for a practicum suite")
    parser.add_argument("--suite", required=True, type=Path)
    parser.add_argument("--golden-out", required=True, type=Path)
    parser.add_argument("--golden-count", type=int, required=True)
    args = parser.parse_args()

    if not 1 <= args.golden_count:
        raise ValueError("--golden-count must be >= 1")
    task_dirs = sorted(p.parent for p in args.suite.glob("*/task.yaml"))
    if len(task_dirs) < args.golden_count + 1:
        raise ValueError(
            f"suite has {len(task_dirs)} tasks; golden-count {args.golden_count} would leave nothing for training"
        )
    golden = task_dirs[: args.golden_count]
    train = task_dirs[args.golden_count :]

    args.golden_out.mkdir(parents=True, exist_ok=False)
    for task in golden:
        shutil.copytree(task, args.golden_out / task.name)

    manifest = {
        "schema_version": "practicum.golden-split/v1alpha1",
        "suite": str(args.suite),
        "golden_task_ids": [task.name for task in golden],
        "train_task_ids": [task.name for task in train],
        "note": "golden tasks must never appear in training evidence; the loop pipeline hard-fails on overlap",
    }
    (args.golden_out / "split-manifest.json").write_text(json.dumps(manifest, indent=2) + chr(10), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
