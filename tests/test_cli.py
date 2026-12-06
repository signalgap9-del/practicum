from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import jsonschema


def run_cli(repo_root: Path, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root / "src") + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "practicum", *args],
        cwd=cwd or repo_root,
        env=env,
        text=True,
        capture_output=True,
        timeout=90,
        check=False,
    )


def test_cli_version_smoke(repo_root: Path) -> None:
    result = run_cli(repo_root, "--version")
    assert result.returncode == 0
    assert "practicum 0.1.0" in result.stdout


def test_cli_demo_smoke(repo_root: Path, tmp_path: Path) -> None:
    result = run_cli(repo_root, "demo", "--out", str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "status=solved" in result.stdout
    evidence_paths = list(tmp_path.glob("*/evidence.json"))
    assert len(evidence_paths) == 1
    report_paths = list(tmp_path.glob("*/report.md"))
    assert len(report_paths) == 1


def test_cli_run_task_and_replay_smoke(repo_root: Path, tmp_path: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"
    result = run_cli(repo_root, "run", "--task", str(task), "--out", str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "status=solved" in result.stdout
    bundle = next(path for path in tmp_path.iterdir() if path.is_dir())

    replay = run_cli(repo_root, "replay", str(bundle), "--out", str(tmp_path / "replay"))
    assert replay.returncode == 0, replay.stderr
    assert "passed=true" in replay.stdout


def test_cli_suite_smoke(repo_root: Path, tmp_path: Path) -> None:
    suite = repo_root / "fixtures" / "infra-config"
    result = run_cli(repo_root, "run", "--suite", str(suite), "--out", str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "tasks=8" in result.stdout
    assert "solved=8" in result.stdout
    summary = json.loads((tmp_path / "suite-summary.json").read_text(encoding="utf-8"))
    assert summary["task_count"] == 8
    assert summary["status_counts"] == {"solved": 8}


def parse_json_envelope(result: subprocess.CompletedProcess[str]) -> dict:
    assert result.stderr == ""
    decoded = json.loads(result.stdout)
    assert decoded["schema_version"] == "practicum.cli-result/v1alpha1"
    assert isinstance(decoded["ok"], bool)
    assert decoded["exit_code"] == result.returncode
    return decoded


def test_cli_json_envelope_for_run_task(repo_root: Path, tmp_path: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"
    result = run_cli(repo_root, "run", "--task", str(task), "--out", str(tmp_path), "--format", "json")
    assert result.returncode == 0, result.stderr
    envelope = parse_json_envelope(result)
    assert envelope["command"] == "run"
    assert envelope["ok"] is True
    assert envelope["errors"] == []
    assert envelope["result"]["task_id"] == "dockerfile-latest-no-user"
    assert envelope["result"]["status"] == "solved"
    assert Path(envelope["result"]["evidence_path"]).is_file()


def test_cli_inspect_solver_view_omits_oracle(repo_root: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"
    result = run_cli(repo_root, "inspect", "--task", str(task), "--role", "solver", "--format", "json")
    assert result.returncode == 0
    envelope = parse_json_envelope(result)
    inspection = envelope["result"]
    assert inspection["role"] == "solver"
    assert inspection["oracle_expectations_included"] is False
    assert "expectations" not in json.dumps(inspection["view"])
    assert "verify" not in inspection["view"]
    assert Path(inspection["input_root"]).is_dir()


def test_cli_inspect_author_view_includes_oracle(repo_root: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"
    result = run_cli(repo_root, "inspect", "--task", str(task), "--role", "author", "--format", "json")
    assert result.returncode == 0
    envelope = parse_json_envelope(result)
    inspection = envelope["result"]
    assert inspection["oracle_expectations_included"] is True
    assert inspection["view"]["verify"]["expectations"]


def test_cli_validate_outputs_machine_readable_summary(repo_root: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"
    result = run_cli(repo_root, "validate", "--task", str(task), "--format", "json")
    assert result.returncode == 0
    envelope = parse_json_envelope(result)
    assert envelope["result"]["valid"] is True
    assert envelope["result"]["input_file_count"] == 1
    assert envelope["result"]["expectation_count"] > 0


def test_cli_verify_broken_workspace_is_machine_readable_failure(repo_root: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"
    workspace = task / "input"
    result = run_cli(repo_root, "verify", "--task", str(task), "--workspace", str(workspace), "--format", "json")
    assert result.returncode == 1
    envelope = parse_json_envelope(result)
    assert envelope["ok"] is False
    assert envelope["errors"] == []
    assert envelope["result"]["completed"] is True
    assert envelope["result"]["passed"] is False
    assert envelope["result"]["verification"]["failed_checks"] > 0


def test_cli_verify_accepts_workspace_repaired_by_external_loop(repo_root: Path, tmp_path: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"
    run = run_cli(repo_root, "run", "--task", str(task), "--out", str(tmp_path / "run"), "--format", "json")
    assert run.returncode == 0
    run_envelope = parse_json_envelope(run)
    workspace = Path(run_envelope["result"]["run_dir"]) / "workspace"
    verify = run_cli(repo_root, "verify", "--task", str(task), "--workspace", str(workspace), "--format", "json")
    assert verify.returncode == 0
    envelope = parse_json_envelope(verify)
    assert envelope["ok"] is True
    assert envelope["result"]["passed"] is True


def test_cli_invalid_input_json_error_is_single_object(repo_root: Path, tmp_path: Path) -> None:
    missing = tmp_path / "missing-task"
    result = run_cli(repo_root, "inspect", "--task", str(missing), "--format", "json")
    assert result.returncode == 2
    envelope = parse_json_envelope(result)
    assert envelope["ok"] is False
    assert envelope["result"] is None
    assert envelope["errors"][0]["code"] == "OPERATIONAL_ERROR"


def load_schema(repo_root: Path, schema_id: str) -> dict:
    return json.loads((repo_root / "schemas" / f"{schema_id}.schema.json").read_text(encoding="utf-8"))


def test_cli_schema_list_and_print(repo_root: Path) -> None:
    listed = run_cli(repo_root, "schema", "list", "--format", "json")
    assert listed.returncode == 0
    envelope = parse_json_envelope(listed)
    schema_ids = envelope["result"]["schema_ids"]
    assert "cli-result" in schema_ids
    assert "task-inspection" in schema_ids
    assert "workspace-verification" in schema_ids

    printed = run_cli(repo_root, "schema", "print", "cli-result")
    assert printed.returncode == 0
    schema = json.loads(printed.stdout)
    assert schema["$schema"].endswith("/schema")
    assert schema["properties"]["schema_version"]["const"] == "practicum.cli-result/v1alpha1"


def test_cli_machine_outputs_validate_against_schemas(repo_root: Path, tmp_path: Path) -> None:
    task = repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user"

    inspect_result = run_cli(repo_root, "inspect", "--task", str(task), "--role", "solver", "--format", "json")
    inspect_envelope = parse_json_envelope(inspect_result)
    jsonschema.validate(inspect_envelope, load_schema(repo_root, "cli-result"))
    jsonschema.validate(inspect_envelope["result"], load_schema(repo_root, "task-inspection"))

    verify_result = run_cli(
        repo_root,
        "verify",
        "--task",
        str(task),
        "--workspace",
        str(task / "input"),
        "--format",
        "json",
    )
    verify_envelope = parse_json_envelope(verify_result)
    jsonschema.validate(verify_envelope, load_schema(repo_root, "cli-result"))
    jsonschema.validate(verify_envelope["result"], load_schema(repo_root, "workspace-verification"))

    suite_result = run_cli(
        repo_root,
        "run",
        "--suite",
        str(repo_root / "fixtures" / "infra-config"),
        "--out",
        str(tmp_path),
        "--format",
        "json",
    )
    suite_envelope = parse_json_envelope(suite_result)
    jsonschema.validate(suite_envelope, load_schema(repo_root, "cli-result"))
    jsonschema.validate(suite_envelope["result"], load_schema(repo_root, "suite-result"))


def test_public_schema_mirror_matches_packaged_schemas(repo_root: Path) -> None:
    public_root = repo_root / "schemas"
    package_root = repo_root / "src" / "practicum" / "schemas"
    public_names = sorted(path.name for path in public_root.glob("*.schema.json"))
    package_names = sorted(path.name for path in package_root.glob("*.schema.json"))
    assert public_names == package_names
    for name in public_names:
        assert (public_root / name).read_text(encoding="utf-8") == (package_root / name).read_text(encoding="utf-8")
