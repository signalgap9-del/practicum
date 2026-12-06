from __future__ import annotations

from pathlib import Path

from practicum.task import SUPPORTED_KINDS, load_task


def test_fixture_suite_loads_eight_valid_tasks(fixture_suite: Path) -> None:
    tasks = [load_task(path) for path in sorted(fixture_suite.glob("*/task.yaml"))]
    assert len(tasks) == 8
    assert {task.kind for task in tasks} == SUPPORTED_KINDS
    assert len({task.task_id for task in tasks}) == 8
    for task in tasks:
        assert task.explanation.strip()
        assert task.input_files
        assert task.expectations
        assert "expectations" not in task.solver_view().to_dict()


def test_symlinked_input_directory_is_rejected(tmp_path: Path) -> None:
    import pytest

    from practicum.errors import TaskValidationError

    task_dir = tmp_path / "task"
    real_input = tmp_path / "real-input"
    task_dir.mkdir()
    real_input.mkdir()
    (real_input / "config.txt").write_text("value\n", encoding="utf-8")
    (task_dir / "task.yaml").write_text(
        """schema_version: practicum.task/v1alpha1
id: symlink-input
kind: dockerfile
title: Symlink input test
summary: Reject symlinked input roots.
input:
  files:
    - config.txt
goal:
  summary: Keep fixture inputs inside the task.
verify:
  expectations:
    - id: text.present
      type: text_contains
      file: config.txt
      value: value
solver:
  max_iterations: 1
explanation: Synthetic fixture-validation test.
""",
        encoding="utf-8",
    )
    try:
        (task_dir / "input").symlink_to(real_input, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"platform does not permit test symlink creation: {exc}")

    with pytest.raises(TaskValidationError, match="must not be a symlink"):
        load_task(task_dir)
