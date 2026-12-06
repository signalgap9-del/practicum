from __future__ import annotations

import os
import socket
import urllib.request
from pathlib import Path

import pytest

from practicum.models import Status
from practicum.runner import run_task


def test_mock_path_needs_no_api_key_or_network(fixture_suite: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_network(*args, **kwargs):  # pragma: no cover - should never be reached
        raise AssertionError("offline mock path attempted network access")

    monkeypatch.setattr(socket, "create_connection", fail_network)
    monkeypatch.setattr(socket.socket, "connect", fail_network)
    monkeypatch.setattr(urllib.request, "urlopen", fail_network)
    for key in list(os.environ):
        upper = key.upper()
        if any(marker in upper for marker in ("API", "TOKEN", "SECRET", "KEY")):
            monkeypatch.delenv(key, raising=False)

    output = run_task(fixture_suite / "dockerfile-latest-no-user", out_root=tmp_path)

    assert output.status == Status.SOLVED
    assert output.evidence_path.is_file()
