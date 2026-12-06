"""Deterministic offline backend implementations for the training loop.

These mocks exercise control-plane wiring only.  They do not train a model,
execute generated commands, open sockets, or measure model intelligence.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from practicum.hashing import sha256_file
from practicum.loop.ports import CheckpointRef, EvalReport, ExecResult
from practicum.loop.spine import canonical_digest


class MockSandboxBackend:
    """No-op sandbox double used to test orchestration without execution."""

    def execute(
        self,
        argv: Sequence[str],
        *,
        workdir: str,
        timeout_s: int,
        env: Mapping[str, str] | None = None,
    ) -> ExecResult:
        if not argv:
            raise ValueError("argv must not be empty")
        if not isinstance(workdir, str) or not workdir.strip():
            raise ValueError("workdir must be a non-empty string")
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, int) or timeout_s < 1:
            raise ValueError("timeout_s must be a positive integer")
        argv_digest = canonical_digest({"argv": list(argv), "env": dict(env or {})})
        return ExecResult(
            exit_code=0,
            stdout=f"mock sandbox: command was not executed; argv_sha256={argv_digest}\n",
            stderr="",
            duration_s=0.0,
        )


class MockTrainingBackend:
    """Content-address a dataset as a fake checkpoint.

    The returned checkpoint is only a digest-bearing reference.  No model weights
    are written and no training framework is imported.
    """

    def train(
        self,
        *,
        dataset_path: str,
        base_model: str,
        config: Mapping[str, Any],
    ) -> CheckpointRef:
        path = Path(dataset_path)
        if not path.is_file():
            raise ValueError(f"dataset_path {dataset_path!r} is not a file")
        if not isinstance(base_model, str) or not base_model.strip():
            raise ValueError("base_model must be a non-empty string")
        dataset_digest = sha256_file(path)
        digest = canonical_digest(
            {
                "backend": "mock-training/v1",
                "base_model": base_model,
                "dataset_digest": dataset_digest,
                "config": dict(config),
            }
        )
        return CheckpointRef(
            uri=f"mock-checkpoint://{digest}",
            digest=digest,
            base_model=base_model,
            dataset_digest=dataset_digest,
        )


def _score(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{field_name} must be a finite number")
    score = float(value)
    if not 0.0 <= score <= 1.0:
        raise ValueError(f"{field_name} must be in [0, 1]")
    return score


def _nonnegative(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative finite number")
    return float(value)


class MockEvalBackend:
    """Deterministic pass^k evaluator driven by an explicit fixture score."""

    def __init__(self, *, pass_at_k: float, sample_count: int = 1) -> None:
        self.pass_at_k = _score(pass_at_k, "pass_at_k")
        if isinstance(sample_count, bool) or not isinstance(sample_count, int) or sample_count < 1:
            raise ValueError("sample_count must be a positive integer")
        self.sample_count = sample_count

    def evaluate(
        self,
        *,
        endpoint: str,
        suite_path: str,
        config: Mapping[str, Any],
    ) -> EvalReport:
        if not isinstance(endpoint, str) or not endpoint.strip():
            raise ValueError("endpoint must be a non-empty string")
        baseline_scores = config.get("baseline_scores", {})
        if not isinstance(baseline_scores, Mapping):
            raise TypeError("baseline_scores must be a mapping")
        baseline = _score(baseline_scores.get("pass_at_k", 0.0), "baseline pass_at_k")
        min_improvement = _nonnegative(config.get("min_improvement", 0.0), "min_improvement")
        k_raw = config.get("k", 1)
        if isinstance(k_raw, bool) or not isinstance(k_raw, int) or k_raw < 1:
            raise ValueError("k must be a positive integer")

        delta = self.pass_at_k - baseline
        passed = delta > 0.0 and delta >= min_improvement
        scores = {"pass_at_k": self.pass_at_k}
        suite = Path(suite_path).name
        details = {
            "backend": "mock-eval/v1",
            "endpoint": endpoint,
            "k": k_raw,
            "baseline_pass_at_k": baseline,
            "candidate_minus_baseline": round(delta, 12),
            "min_improvement": min_improvement,
            "note": "mock pass^k is an explicit harness fixture, not a model quality measurement",
        }
        report_core = {
            "suite": suite,
            "scores": scores,
            "passed": passed,
            "sample_count": self.sample_count,
            "details": details,
        }
        return EvalReport(
            suite=suite,
            scores=scores,
            passed=passed,
            sample_count=self.sample_count,
            report_digest=canonical_digest(report_core),
            details=details,
        )


class MockServingBackend:
    """Return an OpenAI-compatible-looking mock endpoint without sockets."""

    def __init__(self) -> None:
        self.serve_calls: list[dict[str, str]] = []
        self.shutdown_count = 0

    def serve(self, checkpoint: CheckpointRef, *, config: Mapping[str, Any]) -> str:
        config_digest = canonical_digest(dict(config))
        self.serve_calls.append({"checkpoint_digest": checkpoint.digest, "config_digest": config_digest})
        return f"mock+openai://{checkpoint.digest}/v1"

    def shutdown(self) -> None:
        self.shutdown_count += 1
