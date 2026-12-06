"""Offline tests for the real backend adapters (no GPU, no network)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import practicum.loop.backends.eval_openai as eval_mod
from practicum.loop.backends import (
    OpenAISuiteEvalBackend,
    SubprocessTrainingBackend,
    VLLMServingBackend,
)
from practicum.loop.backends.vllm_serving import default_vllm_argv
from practicum.loop.ports import CheckpointRef
from practicum.models import Status


def _write_dataset(tmp_path: Path) -> Path:
    dataset = tmp_path / "dataset.json"
    dataset.write_text('{"schema_version": "practicum.loop-dataset/v1alpha1"}\n', encoding="utf-8")
    return dataset


class TestSubprocessTrainingBackend:
    def test_template_requires_placeholders(self) -> None:
        with pytest.raises(ValueError, match="dataset_path"):
            SubprocessTrainingBackend(command=["python", "train.py"])
        with pytest.raises(ValueError, match="output_dir"):
            SubprocessTrainingBackend(command=["python", "train.py", "{dataset_path}"])

    def test_successful_training_produces_digest_pinned_checkpoint(self, tmp_path: Path) -> None:
        dataset = _write_dataset(tmp_path)
        out = tmp_path / "ckpt"
        command = [
            sys.executable,
            "-c",
            "import pathlib,sys; pathlib.Path(sys.argv[1], 'adapter.bin').write_text('weights')",
            "{output_dir}",
            "{dataset_path}",
        ]
        backend = SubprocessTrainingBackend(command=command)
        ref = backend.train(dataset_path=str(dataset), base_model="base/v0", config={"output_dir": str(out)})
        assert ref.uri == str(out)
        assert len(ref.digest) == 64
        assert ref.base_model == "base/v0"
        assert len(ref.dataset_digest) == 64

    def test_checkpoint_digest_is_content_addressed(self, tmp_path: Path) -> None:
        dataset = _write_dataset(tmp_path)
        command = [
            sys.executable,
            "-c",
            "import pathlib,sys; pathlib.Path(sys.argv[1], 'adapter.bin').write_text('weights')",
            "{output_dir}",
            "{dataset_path}",
        ]
        backend = SubprocessTrainingBackend(command=command)
        ref_a = backend.train(dataset_path=str(dataset), base_model="b", config={"output_dir": str(tmp_path / "a")})
        ref_b = backend.train(dataset_path=str(dataset), base_model="b", config={"output_dir": str(tmp_path / "b")})
        assert ref_a.digest == ref_b.digest

    def test_failed_training_raises_with_stderr_tail(self, tmp_path: Path) -> None:
        dataset = _write_dataset(tmp_path)
        command = [sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(3)"]
        # placeholders injected via config command instead
        template = [sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(3)", "{dataset_path}", "{output_dir}"]
        backend = SubprocessTrainingBackend(command=template)
        assert command  # silence unused; template is the real one
        with pytest.raises(RuntimeError, match="exit code 3"):
            backend.train(dataset_path=str(dataset), base_model="b", config={})

    def test_empty_output_directory_is_rejected(self, tmp_path: Path) -> None:
        dataset = _write_dataset(tmp_path)
        template = [sys.executable, "-c", "pass", "{dataset_path}", "{output_dir}"]
        backend = SubprocessTrainingBackend(command=template)
        with pytest.raises(RuntimeError, match="empty checkpoint"):
            backend.train(dataset_path=str(dataset), base_model="b", config={})


class TestVLLMServingArgv:
    def test_default_argv_includes_speculative_ngram_and_prefix_caching(self) -> None:
        argv = default_vllm_argv(
            model="ckpt/dir",
            port=8123,
            config={
                "speculative_decoding": {"method": "ngram", "num_speculative_tokens": 5},
                "max_model_len": 32768,
                "gpu_memory_utilization": 0.9,
            },
        )
        assert argv[:3] == ["vllm", "serve", "ckpt/dir"]
        assert "--speculative-config" in argv
        spec_idx = argv.index("--speculative-config")
        assert "ngram" in argv[spec_idx + 1]
        assert "--enable-prefix-caching" in argv
        assert "--max-model-len" in argv
        assert "32768" in argv

    def test_argv_rejects_bad_gpu_util(self) -> None:
        with pytest.raises(ValueError, match="gpu_memory_utilization"):
            default_vllm_argv(model="m", port=8000, config={"gpu_memory_utilization": 1.5})


class _FakeProcess:
    def __init__(self, exit_immediately: bool = False) -> None:
        self.returncode = 3 if exit_immediately else None
        self.terminated = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9


class TestVLLMServingBackend:
    def test_spawn_mode_waits_for_health_and_returns_base_url(self, monkeypatch) -> None:
        spawned: dict = {}

        def fake_popen(argv, **kwargs):
            spawned["argv"] = argv
            return _FakeProcess()

        monkeypatch.setattr(VLLMServingBackend, "_health_check", lambda self, url, timeout=5.0: True)
        backend = VLLMServingBackend(popen=fake_popen, sleeper=lambda s: None)
        ref = CheckpointRef(uri="ckpt/dir", digest="a" * 64, base_model="b", dataset_digest="c" * 64)
        url = backend.serve(ref, config={"port": 8123, "speculative_decoding": {"method": "ngram"}})
        assert url == "http://127.0.0.1:8123/v1"
        assert "vllm" in spawned["argv"][0]
        backend.shutdown()

    def test_spawn_mode_raises_when_process_exits_early(self) -> None:
        backend = VLLMServingBackend(popen=lambda argv, **kw: _FakeProcess(exit_immediately=True), sleeper=lambda s: None)
        ref = CheckpointRef(uri="ckpt", digest="a" * 64, base_model="b", dataset_digest="c" * 64)
        with pytest.raises(RuntimeError, match="exited during startup"):
            backend.serve(ref, config={"port": 8124, "startup_timeout_s": 10.0})

    def test_external_endpoint_requires_passing_health_check(self, monkeypatch) -> None:
        monkeypatch.setattr(VLLMServingBackend, "_health_check", lambda self, url, timeout=5.0: False)
        backend = VLLMServingBackend()
        ref = CheckpointRef(uri="ckpt", digest="a" * 64, base_model="b", dataset_digest="c" * 64)
        with pytest.raises(RuntimeError, match="health check"):
            backend.serve(ref, config={"external_endpoint": "http://127.0.0.1:9999/v1"})

    def test_discard_path_shutdown_terminates_owned_process(self, monkeypatch) -> None:
        process = _FakeProcess()

        def fake_popen(argv, **kwargs):
            return process

        monkeypatch.setattr(VLLMServingBackend, "_health_check", lambda self, url, timeout=5.0: True)
        backend = VLLMServingBackend(popen=fake_popen, sleeper=lambda s: None)
        ref = CheckpointRef(uri="ckpt", digest="a" * 64, base_model="b", dataset_digest="c" * 64)
        backend.serve(ref, config={"port": 8125})
        backend.shutdown()
        assert process.terminated is True


class _FakeSuiteOutput:
    def __init__(self, results):
        self.results = results


class _FakeResult:
    def __init__(self, task_id: str, status: Status, evidence_path: Path) -> None:
        self.task_id = task_id
        self.status = status
        self.evidence_path = evidence_path


class TestOpenAISuiteEvalBackend:
    def _fake_run_suite(self, tmp_path: Path, outcomes: list[dict[str, Status]]):
        """Return a run_suite stand-in yielding per-attempt outcomes."""

        calls = {"n": 0}

        def fake_run_suite(suite_path, *, out_root, provider, max_iterations):
            attempt = outcomes[min(calls["n"], len(outcomes) - 1)]
            calls["n"] += 1
            results = []
            for task_id, status in attempt.items():
                evidence = tmp_path / f"evidence-{task_id}-{calls['n']}.json"
                evidence.write_text("{}", encoding="utf-8")
                results.append(_FakeResult(task_id, status, evidence))
            return _FakeSuiteOutput(results)

        return fake_run_suite

    def test_measures_pass_at_k_across_attempts(self, tmp_path: Path, monkeypatch) -> None:
        outcomes = [
            {"task-a": Status.SOLVED, "task-b": Status.BLOCKED},
            {"task-a": Status.BLOCKED, "task-b": Status.BLOCKED},
        ]
        monkeypatch.setattr(eval_mod, "run_suite", self._fake_run_suite(tmp_path, outcomes))
        backend = OpenAISuiteEvalBackend(model="test-model", provider_factory=lambda **kw: object())
        report = backend.evaluate(
            endpoint="http://127.0.0.1:8000/v1",
            suite_path="golden",
            config={"k": 2, "workdir": str(tmp_path / "eval")},
        )
        assert report.scores["pass_at_k"] == 0.5
        assert report.sample_count == 4
        assert len(report.report_digest) == 64
        assert report.details["per_task_statuses"]["task-a"] == ["solved", "blocked"]
        assert len(report.details["evidence_digests"]) == 4

    def test_all_solved_yields_perfect_score(self, tmp_path: Path, monkeypatch) -> None:
        outcomes = [{"task-a": Status.SOLVED, "task-b": Status.SOLVED}]
        monkeypatch.setattr(eval_mod, "run_suite", self._fake_run_suite(tmp_path, outcomes))
        backend = OpenAISuiteEvalBackend(model="m", provider_factory=lambda **kw: object())
        report = backend.evaluate(endpoint="http://127.0.0.1:8000/v1", suite_path="golden", config={"k": 1})
        assert report.scores["pass_at_k"] == 1.0

    def test_requires_model_and_valid_endpoint(self) -> None:
        backend = OpenAISuiteEvalBackend(provider_factory=lambda **kw: object())
        with pytest.raises(ValueError, match="model"):
            backend.evaluate(endpoint="http://127.0.0.1:8000/v1", suite_path="x", config={})
        backend2 = OpenAISuiteEvalBackend(model="m")
        with pytest.raises(ValueError, match="endpoint"):
            backend2.evaluate(endpoint="not-a-url", suite_path="x", config={})
        with pytest.raises(ValueError, match=r"\bk\b"):
            backend2.evaluate(endpoint="http://h/v1", suite_path="x", config={"k": 0})

    def test_endpoint_credentials_are_rejected(self) -> None:
        backend = OpenAISuiteEvalBackend(model="m")
        with pytest.raises(ValueError, match="credentials"):
            backend.evaluate(endpoint="http://user:pw@127.0.0.1/v1", suite_path="x", config={})
