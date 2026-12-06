from __future__ import annotations

from pathlib import Path

from practicum import (
    inspect_task,
    replay_bundle,
    run_task,
    validate_task,
    verify_workspace,
)


def test_public_api_exposes_cross_agent_primitives(repo_root: Path, tmp_path: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"

    validation = validate_task(task)
    assert validation.task_id == "dockerfile-latest-no-user"
    assert validation.expectation_count > 0

    solver_view = inspect_task(task, role="solver")
    assert solver_view.oracle_expectations_included is False
    assert "expectations" not in solver_view.view
    assert Path(solver_view.input_root).is_dir()

    run = run_task(task, out_root=tmp_path / "run")
    assert run.status.value == "solved"

    verification = verify_workspace(task, run.run_dir / "workspace")
    assert verification.completed
    assert verification.passed

    replay = replay_bundle(run.evidence_path.parent, out_dir=tmp_path / "replay")
    assert replay.replay_passed
    assert replay.to_dict()["verification"]["passed"] is True
