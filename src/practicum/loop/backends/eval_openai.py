"""Real evaluation backend: run the golden suite against a live endpoint.

This is the backend that makes the eval gate real.  It drives the existing
deterministic runner with ``OpenAICompatibleProvider`` pointed at the
candidate's OpenAI-compatible endpoint (vllm/sglang/any serving pod) and
measures pass^k as the fraction of golden tasks solved in at least one of k
independent attempts.  No heavyweight dependencies — plain HTTP through the
existing provider adapter.

Honesty notes:
- ``passed`` here is only the backend-local threshold verdict; the pipeline
  recomputes the strict regression gate from ``scores`` and never trusts this
  boolean.
- Every attempt writes full run evidence under the workdir.  Evidence digests
  are threaded into ``details`` so eval claims stay replayable.
"""

from __future__ import annotations

import tempfile
import urllib.parse
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from practicum.hashing import sha256_file
from practicum.loop.ports import EvalReport
from practicum.loop.spine import canonical_digest
from practicum.models import Status
from practicum.providers.openai_compatible import OpenAICompatibleProvider
from practicum.runner import run_suite


def _validate_endpoint(endpoint: str) -> str:
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ValueError("eval endpoint must be a non-empty string")
    parsed = urllib.parse.urlparse(endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("eval endpoint must be an absolute http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("eval endpoint must not embed credentials")
    return endpoint.rstrip("/")


class OpenAISuiteEvalBackend:
    """Endpoint + golden suite in, measured pass^k report out."""

    def __init__(
        self,
        *,
        model: str | None = None,
        api_key_env: str | None = None,
        timeout_seconds: float = 60.0,
        provider_factory: Callable[..., Any] = OpenAICompatibleProvider,
    ) -> None:
        if model is not None and (not isinstance(model, str) or not model.strip()):
            raise ValueError("model must be a non-empty string when given")
        self.model = model
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds
        self.provider_factory = provider_factory

    def evaluate(
        self,
        *,
        endpoint: str,
        suite_path: str,
        config: Mapping[str, Any],
    ) -> EvalReport:
        base_url = _validate_endpoint(endpoint)
        model = config.get("model") or self.model
        if not isinstance(model, str) or not model.strip():
            raise ValueError("eval config requires a model name (endpoint serving is model-specific)")

        k_raw = config.get("k", 1)
        if isinstance(k_raw, bool) or not isinstance(k_raw, int) or not 1 <= k_raw <= 8:
            raise ValueError("eval config k must be an integer in [1, 8]")
        max_iterations_raw = config.get("max_iterations")
        if max_iterations_raw is not None and (
            isinstance(max_iterations_raw, bool) or not isinstance(max_iterations_raw, int)
        ):
            raise TypeError("eval config max_iterations must be an integer when given")

        workdir_raw = config.get("workdir")
        if workdir_raw is None:
            workdir = Path(tempfile.mkdtemp(prefix="practicum-eval-"))
        else:
            workdir = Path(str(workdir_raw))
            workdir.mkdir(parents=True, exist_ok=True)

        provider = self.provider_factory(
            base_url=base_url,
            model=model.strip(),
            api_key_env=self.api_key_env,
            timeout_seconds=self.timeout_seconds,
        )

        per_task: dict[str, list[str]] = {}
        evidence_digests: list[str] = []
        for attempt in range(k_raw):
            output = run_suite(
                suite_path,
                out_root=workdir / f"attempt-{attempt}",
                provider=provider,
                max_iterations=max_iterations_raw,
            )
            for result in output.results:
                per_task.setdefault(result.task_id, []).append(result.status.value)
                evidence_digests.append(sha256_file(result.evidence_path))

        if not per_task:
            raise ValueError(f"golden suite {suite_path} produced no task results")

        solved_any = sum(1 for statuses in per_task.values() if Status.SOLVED.value in statuses)
        task_count = len(per_task)
        pass_at_k = solved_any / task_count
        pass_threshold = float(config.get("pass_threshold", 0.0))

        details: dict[str, Any] = {
            "endpoint_host": urllib.parse.urlparse(base_url).netloc,
            "model": model.strip(),
            "k": k_raw,
            "task_count": task_count,
            "solved_in_any_attempt": solved_any,
            "per_task_statuses": {task_id: statuses for task_id, statuses in sorted(per_task.items())},
            "evidence_digests": sorted(evidence_digests),
            "workdir": str(workdir),
            "note": "measured pass^k = fraction of golden tasks solved in at least one of k independent attempts",
        }
        return EvalReport(
            suite=str(suite_path),
            scores={"pass_at_k": pass_at_k},
            passed=pass_at_k >= pass_threshold,
            sample_count=task_count * k_raw,
            report_digest=canonical_digest(details),
            details=details,
        )
