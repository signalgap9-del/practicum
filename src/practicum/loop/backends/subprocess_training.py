"""Training backend that orchestrates an external trainer subprocess.

The core package never imports torch/trl/transformers.  Instead this backend
runs a caller-configured command (the RunPod bundle ships
``runpod/train_sft.py`` / ``runpod/train_dpo.py``) whose own environment
carries the heavy dependencies.  The contract stays the same as every other
backend: dataset in, content-addressed checkpoint out — the output directory
is hashed so the checkpoint reference is replay-pinned.

The command template uses ``str.format`` placeholders: ``{dataset_path}``,
``{output_dir}``, ``{base_model}``.  Example::

    ["python", "runpod/train_sft.py", "--dataset", "{dataset_path}",
     "--base-model", "{base_model}", "--output-dir", "{output_dir}"]
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from practicum.hashing import hash_directory, sha256_file
from practicum.loop.ports import CheckpointRef

_DEFAULT_TIMEOUT_S = 6 * 3600.0


class SubprocessTrainingBackend:
    """Dataset in, digest-pinned checkpoint out, via an external trainer."""

    def __init__(
        self,
        *,
        command: Sequence[str] | None = None,
        runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    ) -> None:
        if command is not None:
            if not command or not all(isinstance(part, str) and part for part in command):
                raise ValueError("command template must be a non-empty sequence of strings")
            if not any("{dataset_path}" in part for part in command):
                raise ValueError("command template must reference {dataset_path}")
            if not any("{output_dir}" in part for part in command):
                raise ValueError("command template must reference {output_dir}")
        self.command = tuple(command) if command is not None else None
        self._runner = runner

    def train(
        self,
        *,
        dataset_path: str,
        base_model: str,
        config: Mapping[str, Any],
    ) -> CheckpointRef:
        dataset = Path(dataset_path)
        if not dataset.is_file():
            raise ValueError(f"dataset path {dataset_path} is not a file")

        template = config.get("command", self.command)
        if template is None:
            raise ValueError(
                "no training command configured: pass command= to the constructor "
                "or config['command'] (see runpod/train_sft.py for the reference trainer)"
            )
        if not isinstance(template, (list, tuple)) or not all(isinstance(p, str) for p in template):
            raise TypeError("training command template must be a sequence of strings")

        output_raw = config.get("output_dir")
        output_dir = Path(str(output_raw)) if output_raw is not None else Path(tempfile.mkdtemp(prefix="practicum-ckpt-"))
        output_dir.mkdir(parents=True, exist_ok=True)

        timeout_raw = float(config.get("timeout_s", _DEFAULT_TIMEOUT_S))
        if not 60.0 <= timeout_raw <= 48 * 3600.0:
            raise ValueError("training timeout_s must be in [60, 172800]")

        argv = [
            part.format(dataset_path=str(dataset), output_dir=str(output_dir), base_model=base_model)
            for part in template
        ]
        started = time.monotonic()
        completed = self._runner(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout_raw,
        )
        duration = time.monotonic() - started
        if completed.returncode != 0:
            tail = (completed.stderr or "")[-2000:]
            raise RuntimeError(
                f"training command failed with exit code {completed.returncode} after {duration:.1f}s: {tail}"
            )

        if not any(output_dir.iterdir()):
            raise RuntimeError("training command exited zero but produced an empty checkpoint directory")

        digest, _manifest = hash_directory(output_dir)
        return CheckpointRef(
            uri=str(output_dir),
            digest=digest,
            base_model=base_model,
            dataset_digest=sha256_file(dataset),
        )
