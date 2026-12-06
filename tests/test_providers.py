from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from practicum.errors import ProviderError
from practicum.providers.base import SolverContext
from practicum.providers.external_cli import ExternalCLIProvider
from practicum.providers.openai_compatible import OpenAICompatibleProvider
from practicum.runner import run_task
from practicum.task import load_task


def test_openai_adapter_requires_explicit_endpoint_and_model(tmp_path: Path, fixture_suite: Path) -> None:
    task = load_task(fixture_suite / "dockerfile-latest-no-user").solver_view()
    context = SolverContext(task=task, workspace=tmp_path, iteration=1, max_iterations=1)
    provider = OpenAICompatibleProvider(base_url=None, model=None)
    with pytest.raises(ProviderError, match="requires explicit base_url and model"):
        provider.propose(context)


def test_openai_adapter_rejects_embedded_credentials() -> None:
    with pytest.raises(ValueError, match="embedded credentials"):
        OpenAICompatibleProvider(base_url="https://user:password@example.invalid/v1", model="x")


def test_openai_payload_excludes_verifier_expectations(tmp_path: Path, fixture_suite: Path) -> None:
    task_spec = load_task(fixture_suite / "dockerfile-latest-no-user")
    workspace_file = tmp_path / "Dockerfile"
    workspace_file.write_text("FROM python:latest\n", encoding="utf-8")
    context = SolverContext(task=task_spec.solver_view(), workspace=tmp_path, iteration=1, max_iterations=2)
    provider = OpenAICompatibleProvider(base_url="http://127.0.0.1:9/v1", model="offline-test-model")

    payload = provider._payload(context)
    serialized = json.dumps(payload, sort_keys=True)

    assert "docker.base-image-pinned" not in serialized
    assert "verify" not in serialized
    assert "goal" in serialized
    assert "Dockerfile" in serialized


def _write_fake_agent(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")


def test_external_custom_agent_end_to_end_solves_fixture(repo_root: Path, tmp_path: Path, fixture_suite: Path) -> None:
    agent_script = tmp_path / "fake_external_agent.py"
    _write_fake_agent(
        agent_script,
        """from pathlib import Path

path = Path("Dockerfile")
text = path.read_text(encoding="utf-8")
text = text.replace("FROM python:latest", "FROM python:3.12-slim")
if "EXPOSE 8080" not in text:
    text = text.replace('CMD ["python","app.py"]', 'EXPOSE 8080\\nUSER app\\nCMD ["python","app.py"]')
path.write_text(text, encoding="utf-8")
""",
    )
    command = f'"{sys.executable}" "{agent_script}"'
    provider = ExternalCLIProvider(agent="external", command=command, timeout_seconds=30)
    task_dir = fixture_suite / "dockerfile-latest-no-user"

    output = run_task(task_dir, out_root=tmp_path / "run", provider=provider)

    assert output.status.value == "solved"
    evidence = json.loads(output.evidence_path.read_text(encoding="utf-8"))
    assert evidence["solver"]["provider"] == "external-cli"
    first_iteration = evidence["iterations"][0]
    assert first_iteration["apply_status"] == "applied"
    assert first_iteration["changed_files"] == ["Dockerfile"]
    assert "docker.base-image-pinned" not in json.dumps(evidence["solver"])
    assert (repo_root / "fixtures" / "infra-config" / "dockerfile-latest-no-user" / "input" / "Dockerfile").read_text(
        encoding="utf-8"
    ).startswith("FROM python:latest")


def test_external_custom_agent_requires_declared_file_edit(tmp_path: Path, fixture_suite: Path) -> None:
    task_spec = load_task(fixture_suite / "dockerfile-latest-no-user")
    workspace = tmp_path / "workspace"
    shutil.copytree(task_spec.source_dir / "input", workspace)
    agent_script = tmp_path / "noop_agent.py"
    _write_fake_agent(agent_script, "print('nothing to do')\n")
    command = f'"{sys.executable}" "{agent_script}"'
    provider = ExternalCLIProvider(agent="external", command=command, timeout_seconds=30)
    context = SolverContext(task=task_spec.solver_view(), workspace=workspace, iteration=1, max_iterations=1)

    with pytest.raises(ProviderError, match="did not modify any declared input file"):
        provider.propose(context)


def test_external_custom_agent_rejects_deleted_declared_file(tmp_path: Path, fixture_suite: Path) -> None:
    task_spec = load_task(fixture_suite / "dockerfile-latest-no-user")
    workspace = tmp_path / "workspace"
    shutil.copytree(task_spec.source_dir / "input", workspace)
    agent_script = tmp_path / "delete_agent.py"
    _write_fake_agent(agent_script, "from pathlib import Path\nPath('Dockerfile').unlink()\n")
    command = f'"{sys.executable}" "{agent_script}"'
    provider = ExternalCLIProvider(agent="external", command=command, timeout_seconds=30)
    context = SolverContext(task=task_spec.solver_view(), workspace=workspace, iteration=1, max_iterations=1)

    with pytest.raises(ProviderError, match="deleted declared input file"):
        provider.propose(context)
