"""vllm serving backend: checkpoint in, OpenAI-compatible endpoint out.

Two modes, both stdlib-only:

- ``spawn``: launch ``vllm serve`` (or an explicit argv template) as a child
  process, poll ``/v1/models`` until the server reports ready, return the base
  URL.  ``shutdown`` terminates the process group.
- ``external``: the pod/server is already running elsewhere (RunPod console,
  separate GPU node); the backend only health-checks the caller-supplied
  endpoint and never owns a process.

The adapter is deliberately thin: serving optimization flags (n-gram
speculative decoding, prefix caching, quantization) live in config/argv, not
in code, so researchers tune them without touching the control plane.
"""

from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from practicum.loop.ports import CheckpointRef


def _validate_port(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1024 <= value <= 65535:
        raise ValueError("serving port must be an integer in [1024, 65535]")
    return value


def default_vllm_argv(*, model: str, port: int, config: Mapping[str, Any]) -> list[str]:
    """Build a vllm serve argv from structured config.

    ``speculative``/``max_model_len``/``gpu_memory_utilization`` mirror the
    validated loop-config profiles; anything else belongs in ``extra_args``.
    """

    argv = ["vllm", "serve", model, "--port", str(port), "--host", "127.0.0.1"]
    speculative = config.get("speculative_decoding")
    if speculative is not None:
        if not isinstance(speculative, Mapping):
            raise TypeError("speculative_decoding config must be a mapping")
        argv += ["--speculative-config", json.dumps(dict(speculative), separators=(",", ":"))]
    max_len = config.get("max_model_len")
    if max_len is not None:
        if isinstance(max_len, bool) or not isinstance(max_len, int) or max_len < 512:
            raise ValueError("max_model_len must be an integer >= 512")
        argv += ["--max-model-len", str(max_len)]
    util = config.get("gpu_memory_utilization")
    if util is not None:
        util_f = float(util)
        if not 0.5 <= util_f <= 0.98:
            raise ValueError("gpu_memory_utilization must be in [0.5, 0.98]")
        argv += ["--gpu-memory-utilization", str(util_f)]
    if config.get("enable_prefix_caching", True):
        argv += ["--enable-prefix-caching"]
    served_name = config.get("served_model_name")
    if served_name is not None:
        argv += ["--served-model-name", str(served_name)]
    extra = config.get("extra_args", ())
    if extra:
        if not isinstance(extra, (list, tuple)) or not all(isinstance(a, str) for a in extra):
            raise TypeError("extra_args must be a list of strings")
        argv += list(extra)
    return argv


class VLLMServingBackend:
    """Checkpoint in, OpenAI-compatible base URL out."""

    def __init__(
        self,
        *,
        popen: Callable[..., Any] = subprocess.Popen,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._popen = popen
        self._sleep = sleeper
        self._process: Any = None
        self._owns_process = False

    def _health_check(self, base_url: str, *, timeout: float = 5.0) -> bool:
        try:
            with urllib.request.urlopen(base_url + "/models", timeout=timeout) as response:
                return response.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def serve(self, checkpoint: CheckpointRef, *, config: Mapping[str, Any]) -> str:
        external = config.get("external_endpoint")
        if external is not None:
            base_url = str(external).rstrip("/")
            if not self._health_check(base_url):
                raise RuntimeError(f"external endpoint {base_url} failed the /v1/models health check")
            self._owns_process = False
            return base_url

        port = _validate_port(config.get("port", 8000))
        startup_timeout = float(config.get("startup_timeout_s", 600.0))
        if not 10.0 <= startup_timeout <= 3600.0:
            raise ValueError("startup_timeout_s must be in [10, 3600]")

        argv_template = config.get("argv")
        if argv_template is not None:
            if not isinstance(argv_template, (list, tuple)) or not all(isinstance(a, str) for a in argv_template):
                raise TypeError("argv override must be a list of strings")
            argv = [part.format(model=checkpoint.uri, port=port) for part in argv_template]
        else:
            argv = default_vllm_argv(model=checkpoint.uri, port=port, config=config)

        self._process = self._popen(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self._owns_process = True
        base_url = f"http://127.0.0.1:{port}/v1"

        deadline = time.monotonic() + startup_timeout
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                self._owns_process = False
                raise RuntimeError(f"vllm serve exited during startup with code {self._process.returncode}")
            if self._health_check(base_url):
                return base_url
            self._sleep(2.0)
        self.shutdown()
        raise RuntimeError(f"vllm serve did not become ready within {startup_timeout}s")

    def shutdown(self) -> None:
        if not self._owns_process or self._process is None:
            return
        process = self._process
        self._process = None
        self._owns_process = False
        if process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
