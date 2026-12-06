from __future__ import annotations

import json
from pathlib import Path

from practicum.replay import replay_bundle
from practicum.runner import run_task


def test_replay_reverifies_bundle_without_provider(fixture_suite: Path, tmp_path: Path) -> None:
    output = run_task(fixture_suite / "dockerfile-add-cmd-missing", out_root=tmp_path)
    replay = replay_bundle(output.run_dir, out_dir=tmp_path / "replay-out")

    assert replay.replay_passed
    assert replay.original_status == "solved"
    assert replay.reverified_status == "solved"
    assert replay.replay_json_path.is_file()
    decoded = json.loads(replay.replay_json_path.read_text(encoding="utf-8"))
    assert decoded["solver_invoked"] is False
    assert decoded["provider_invoked"] is False
    assert decoded["checks"]["artifact_integrity"]["passed"] is True
    assert decoded["checks"]["input_hash"]["passed"] is True


def test_replay_detects_final_artifact_tampering(fixture_suite: Path, tmp_path: Path) -> None:
    output = run_task(fixture_suite / "dockerfile-add-cmd-missing", out_root=tmp_path)
    final_file = output.run_dir / "artifacts" / "final" / "Dockerfile"
    final_file.write_text("FROM scratch\n", encoding="utf-8", newline="\n")

    replay = replay_bundle(output.run_dir, out_dir=tmp_path / "replay-out")

    assert not replay.replay_passed
    decoded = json.loads(replay.replay_json_path.read_text(encoding="utf-8"))
    assert decoded["checks"]["artifact_integrity"]["passed"] is False


def test_replay_detects_undeclared_extra_artifact(fixture_suite: Path, tmp_path: Path) -> None:
    output = run_task(fixture_suite / "dockerfile-add-cmd-missing", out_root=tmp_path)
    extra = output.run_dir / "artifacts" / "final" / "unexpected.txt"
    extra.write_text("tamper\n", encoding="utf-8")

    replay = replay_bundle(output.run_dir, out_dir=tmp_path / "replay-out")

    assert not replay.replay_passed
    decoded = json.loads(replay.replay_json_path.read_text(encoding="utf-8"))
    artifact_check = decoded["checks"]["artifact_integrity"]
    assert artifact_check["passed"] is False
    assert any("not declared" in failure["reason"] for failure in artifact_check["failures"])
