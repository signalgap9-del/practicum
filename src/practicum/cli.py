"""Command-line interface for Practicum."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path
from typing import Any

from . import __version__
from .api import inspect_task, validate_task, verify_workspace
from .errors import PracticumError
from .evidence import write_json
from .hashing import canonical_json
from .loop.pipeline import run_training_loop
from .models import Status
from .providers.external_cli import ExternalCLIProvider
from .providers.mock import MockRepairProvider
from .providers.openai_compatible import OpenAICompatibleProvider
from .replay import replay_bundle
from .runner import run_suite, run_task
from .task import load_task

_DEMO_TASK = "dockerfile-latest-no-user"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _default_fixture_suite() -> Path:
    return _repo_root() / "fixtures" / "infra-config"


def _demo_task_path() -> Path:
    source_tree_task = _default_fixture_suite() / _DEMO_TASK
    if (source_tree_task / "task.yaml").is_file():
        return source_tree_task
    packaged = files("practicum").joinpath("demo_fixture")
    if packaged.joinpath("task.yaml").is_file():
        return Path(str(packaged))
    raise ValueError("demo fixture is unavailable in both source tree and installed package")


def _add_format_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="output format (default: text); JSON mode writes exactly one JSON object to stdout",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="practicum",
        description="Solver-building harness: models propose, tools decide, evidence is portable.",
    )
    parser.add_argument("--version", action="version", version=f"practicum {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo = subparsers.add_parser("demo", help="run one deterministic offline demo task")
    demo.add_argument("--out", type=Path, default=Path(".practicum/demo"), help="output root (default: .practicum/demo)")
    demo.add_argument("--max-iterations", type=int, default=None, help="override bounded repair iterations (1-10)")
    _add_format_argument(demo)

    validate = subparsers.add_parser("validate", help="validate one task fixture without running a solver")
    validate.add_argument("--task", type=Path, required=True, help="task directory or task.yaml file")
    _add_format_argument(validate)

    inspect = subparsers.add_parser("inspect", help="print a role-scoped machine-readable task view")
    inspect.add_argument("--task", type=Path, required=True, help="task directory or task.yaml file")
    inspect.add_argument("--role", choices=("solver", "author", "verifier"), default="solver", help="task-view role (default: solver)")
    _add_format_argument(inspect)

    run = subparsers.add_parser("run", help="run one task fixture or a fixture suite")
    target = run.add_mutually_exclusive_group(required=True)
    target.add_argument("--task", type=Path, help="task directory or task.yaml file")
    target.add_argument("--suite", type=Path, help="suite directory containing direct-child task directories")
    run.add_argument("--out", type=Path, default=None, help="output root (default: .practicum/runs or .practicum/suite)")
    run.add_argument(
        "--provider",
        choices=("mock", "openai-compatible", "claude-code", "codex", "external"),
        default="mock",
        help="solver provider (default: mock)",
    )
    run.add_argument("--max-iterations", type=int, default=None, help="override bounded repair iterations (1-10)")
    run.add_argument("--openai-base-url", default=None, help="explicit OpenAI-compatible base URL; no default endpoint exists")
    run.add_argument("--openai-model", default=None, help="explicit model name for openai-compatible provider")
    run.add_argument("--openai-api-key-env", default=None, help="environment variable containing an optional API key")
    run.add_argument("--openai-timeout", type=float, default=30.0, help="provider timeout in seconds (default: 30)")
    run.add_argument("--external-command", default=None, help="trusted command template for --provider external")
    run.add_argument("--external-model", default=None, help="optional model override for external coding-agent providers")
    run.add_argument("--external-timeout", type=float, default=300.0, help="external coding-agent timeout in seconds (default: 300)")
    run.add_argument("--external-max-budget-usd", type=float, default=None, help="optional Claude Code print-mode budget cap")
    run.add_argument("--no-fail", action="store_true", help="write results and exit zero even when tasks do not solve")
    _add_format_argument(run)

    verify = subparsers.add_parser("verify", help="independently verify a caller-supplied workspace")
    verify.add_argument("--task", type=Path, required=True, help="task directory or task.yaml file")
    verify.add_argument("--workspace", type=Path, required=True, help="copied candidate workspace to judge")
    verify.add_argument("--out", type=Path, default=None, help="optional directory for verification.json")
    _add_format_argument(verify)

    schema = subparsers.add_parser("schema", help="list or print versioned JSON schemas")
    schema_commands = schema.add_subparsers(dest="schema_command", required=True)
    schema_list = schema_commands.add_parser("list", help="list available schema identifiers")
    _add_format_argument(schema_list)
    schema_print = schema_commands.add_parser("print", help="print one raw JSON schema document")
    schema_print.add_argument("schema_id", help="schema identifier such as cli-result or task-inspection")

    replay = subparsers.add_parser("replay", help="re-verify an evidence bundle without solver/provider")
    replay.add_argument("bundle", type=Path, help="evidence bundle directory or evidence.json")
    replay.add_argument("--out", type=Path, default=None, help="directory for replay.json/report (default: bundle directory)")
    _add_format_argument(replay)

    loop = subparsers.add_parser(
        "loop",
        help="run the training loop (offline mock backends by default; real backends via --backend-config)",
    )
    loop.add_argument("--evidence", type=Path, action="append", required=True, help="evidence bundle dir or evidence.json; repeatable")
    loop.add_argument("--golden-suite", type=Path, required=True, help="held-out eval suite (must be task-disjoint from evidence)")
    loop.add_argument("--out", type=Path, default=Path(".practicum/loop"), help="loop output directory (default: .practicum/loop)")
    loop.add_argument("--base-model", required=True, help="base model identifier recorded in the checkpoint reference")
    loop.add_argument("--baseline-pass-at-k", type=float, required=True, help="previous round pass^k the candidate must strictly beat")
    loop.add_argument("--min-improvement", type=float, default=0.0, help="minimum pass^k delta required for promotion (default: 0)")
    loop.add_argument(
        "--mock-pass-at-k",
        type=float,
        default=1.0,
        help="offline fixture score for the mock eval backend (default: 1.0); never a real model result",
    )
    loop.add_argument(
        "--backend-config",
        type=Path,
        default=None,
        help="JSON file selecting real backends: keys training_command (list), serving (object), eval (object with model)",
    )
    _add_format_argument(loop)
    return parser


def _make_provider(args: argparse.Namespace):
    if args.provider == "mock":
        return MockRepairProvider()
    if args.provider in {"claude-code", "codex", "external"}:
        return ExternalCLIProvider(
            agent=args.provider,
            command=args.external_command,
            model=args.external_model,
            timeout_seconds=args.external_timeout,
            max_budget_usd=args.external_max_budget_usd,
        )
    if not args.openai_base_url or not args.openai_model:
        raise ValueError(
            "--provider openai-compatible requires --openai-base-url and --openai-model; no endpoint is implicit"
        )
    return OpenAICompatibleProvider(
        base_url=args.openai_base_url,
        model=args.openai_model,
        api_key_env=args.openai_api_key_env,
        timeout_seconds=args.openai_timeout,
    )


def _envelope(
    command: str,
    *,
    result: dict[str, Any] | None,
    ok: bool,
    exit_code: int,
    warnings: list[str] | None = None,
    errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": "practicum.cli-result/v1alpha1",
        "command": command,
        "practicum_version": __version__,
        "ok": ok,
        "exit_code": exit_code,
        "result": result,
        "warnings": warnings or [],
        "errors": errors or [],
    }


def _emit(
    args: argparse.Namespace,
    *,
    result: dict[str, Any],
    ok: bool,
    exit_code: int,
    text_lines: list[str],
    warnings: list[str] | None = None,
) -> int:
    if args.format == "json":
        sys.stdout.write(
            canonical_json(
                _envelope(args.command, result=result, ok=ok, exit_code=exit_code, warnings=warnings),
                pretty=True,
            )
        )
    else:
        for line in text_lines:
            print(line)
    return exit_code


def _schema_ids() -> list[str]:
    schema_root = files("practicum").joinpath("schemas")
    return sorted(
        path.name.removesuffix(".schema.json")
        for path in schema_root.iterdir()
        if path.name.endswith(".schema.json")
    )


def _schema_text(schema_id: str) -> str:
    if schema_id not in _schema_ids():
        raise ValueError(f"unknown schema_id {schema_id!r}; use practicum schema list")
    return files("practicum").joinpath("schemas", f"{schema_id}.schema.json").read_text(encoding="utf-8")


def _schema_command(args: argparse.Namespace) -> int:
    if args.schema_command == "list":
        schema_ids = _schema_ids()
        result = {
            "schema_version": "practicum.schema-list/v1alpha1",
            "schema_ids": schema_ids,
            "count": len(schema_ids),
        }
        return _emit(
            args,
            result=result,
            ok=True,
            exit_code=0,
            text_lines=["practicum schemas:", *[f"  {schema_id}" for schema_id in schema_ids]],
        )
    if args.schema_command == "print":
        sys.stdout.write(_schema_text(args.schema_id))
        return 0
    raise ValueError(f"unknown schema command {args.schema_command!r}")


def _demo_command(args: argparse.Namespace) -> int:
    task = _demo_task_path()
    output = run_task(task, out_root=args.out, max_iterations=args.max_iterations)
    ok = output.status == Status.SOLVED
    result = output.to_dict()
    result["demo"] = True
    result["deterministic_mock_provider"] = True
    return _emit(
        args,
        result=result,
        ok=ok,
        exit_code=0 if ok else 1,
        text_lines=[
            f"practicum demo: status={output.status.value}",
            f"task={output.task_id} iterations={len(output.iterations)}",
            f"evidence={output.evidence_path}",
            f"report={output.report_path}",
            "The deterministic mock proposed a patch; the independent verifier decided the result.",
        ],
    )


def _validate_command(args: argparse.Namespace) -> int:
    validation = validate_task(args.task)
    result = validation.to_dict()
    return _emit(
        args,
        result=result,
        ok=True,
        exit_code=0,
        text_lines=[
            f"practicum validate: task={validation.task_id} valid=true",
            f"kind={validation.kind} input_files={validation.input_file_count} expectations={validation.expectation_count}",
        ],
    )


def _inspect_command(args: argparse.Namespace) -> int:
    inspection = inspect_task(args.task, role=args.role)
    result = inspection.to_dict()
    return _emit(
        args,
        result=result,
        ok=True,
        exit_code=0,
        text_lines=[
            f"practicum inspect: task={inspection.task_id} role={inspection.role}",
            f"input_root={inspection.input_root}",
            f"input_files={','.join(inspection.input_files)}",
            f"oracle_expectations_included={str(inspection.oracle_expectations_included).lower()}",
        ],
    )


def _run_command(args: argparse.Namespace) -> int:
    provider = _make_provider(args)
    if args.task is not None:
        out = args.out or Path(".practicum/runs")
        output = run_task(args.task, out_root=out, provider=provider, max_iterations=args.max_iterations)
        ok = output.status == Status.SOLVED
        exit_code = 0 if ok or args.no_fail else 1
        return _emit(
            args,
            result=output.to_dict(),
            ok=ok,
            exit_code=exit_code,
            text_lines=[
                f"practicum run: task={output.task_id} status={output.status.value}",
                f"evidence={output.evidence_path}",
                f"report={output.report_path}",
            ],
        )

    out = args.out or Path(".practicum/suite")
    suite = run_suite(args.suite, out_root=out, provider=provider, max_iterations=args.max_iterations)
    counts: dict[str, int] = {}
    for task_result in suite.results:
        counts[task_result.status.value] = counts.get(task_result.status.value, 0) + 1
    count_text = ",".join(f"{name}={count}" for name, count in sorted(counts.items()))
    ok = suite.all_solved
    exit_code = 0 if ok or args.no_fail else 1
    return _emit(
        args,
        result=suite.to_dict(),
        ok=ok,
        exit_code=exit_code,
        text_lines=[
            f"practicum suite: tasks={len(suite.results)} {count_text}",
            f"summary={suite.summary_path}",
            f"report={suite.report_path}",
        ],
    )


def _verify_command(args: argparse.Namespace) -> int:
    task = load_task(args.task)
    workspace = args.workspace.resolve()
    verification = verify_workspace(args.task, workspace)
    verification_path: Path | None = None
    if args.out is not None:
        verification_path = args.out / "verification.json"
        write_json(
            verification_path,
            {
                "schema_version": "practicum.workspace-verification/v1alpha1",
                "task_id": task.task_id,
                "workspace": str(workspace),
                "verification": verification.to_dict(),
            },
        )
    ok = verification.completed and verification.passed
    result = {
        "schema_version": "practicum.workspace-verification/v1alpha1",
        "task_id": task.task_id,
        "workspace": str(workspace),
        "passed": verification.passed,
        "completed": verification.completed,
        "verification": verification.to_dict(),
        "verification_path": str(verification_path) if verification_path else None,
    }
    return _emit(
        args,
        result=result,
        ok=ok,
        exit_code=0 if ok else 1,
        text_lines=[
            f"practicum verify: task={task.task_id} passed={str(verification.passed).lower()}",
            f"checks={verification.passed_count}/{verification.required_count} required passed",
            f"verification_json={verification_path}" if verification_path else "verification_json=<stdout only>",
        ],
    )


def _replay_command(args: argparse.Namespace) -> int:
    output = replay_bundle(args.bundle, out_dir=args.out)
    ok = output.replay_passed
    return _emit(
        args,
        result=output.to_dict(),
        ok=ok,
        exit_code=0 if ok else 1,
        text_lines=[
            (
                "practicum replay: "
                f"passed={str(output.replay_passed).lower()} "
                f"original={output.original_status} reverified={output.reverified_status}"
            ),
            f"replay_json={output.replay_json_path}",
            f"replay_report={output.replay_report_path}",
        ],
    )


def _loop_command(args: argparse.Namespace) -> int:
    training_backend = None
    eval_backend = None
    serving_backend = None
    training_config: dict[str, Any] = {}
    eval_config: dict[str, Any] = {}
    serving_config: dict[str, Any] = {}
    backend_mode = "mock"

    if args.backend_config is not None:
        raw = json.loads(args.backend_config.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("backend config must be a JSON object")
        from .loop.backends import (
            OpenAISuiteEvalBackend,
            SubprocessTrainingBackend,
            VLLMServingBackend,
        )

        backend_mode = "real"
        command = raw.get("training_command")
        if command is not None:
            training_backend = SubprocessTrainingBackend(command=command)
        serving_config = dict(raw.get("serving") or {})
        eval_config = dict(raw.get("eval") or {})
        training_config = dict(raw.get("training") or {})
        serving_backend = VLLMServingBackend()
        eval_model = eval_config.pop("model", None)
        eval_backend = OpenAISuiteEvalBackend(model=eval_model)
    else:
        from .loop.mocks import MockEvalBackend

        eval_backend = MockEvalBackend(pass_at_k=args.mock_pass_at_k)

    loop_result = run_training_loop(
        evidence_paths=list(args.evidence),
        golden_suite_path=args.golden_suite,
        out_dir=args.out,
        base_model=args.base_model,
        baseline_scores={"pass_at_k": args.baseline_pass_at_k},
        min_improvement=args.min_improvement,
        training_backend=training_backend,
        eval_backend=eval_backend,
        serving_backend=serving_backend,
        training_config=training_config,
        eval_config=eval_config,
        serving_config=serving_config,
    )
    result = loop_result.to_dict()
    result["backend_mode"] = backend_mode
    if backend_mode == "mock":
        result["mock_fixture_warning"] = (
            "mock eval scores are deterministic fixtures exercising control-plane wiring; "
            "they are not model-quality measurements"
        )
    decision = loop_result.decision
    return _emit(
        args,
        result=result,
        ok=True,
        exit_code=0,
        text_lines=[
            f"practicum loop: decision={decision} backend_mode={backend_mode}",
            f"baseline_pass^k={args.baseline_pass_at_k} scores in {args.out / 'eval-report.json'}",
            f"dataset={args.out / 'dataset.json'}",
            f"loop_evidence={args.out / 'loop-evidence.json'}",
            "promotion means the strict regression gate passed; discard means serving was shut down." if decision == "discarded"
            else "candidate promoted; endpoint recorded in loop evidence.",
        ],
    )


def _error_payload(command: str, exc: BaseException) -> dict[str, Any]:
    return _envelope(
        command,
        result=None,
        ok=False,
        exit_code=2,
        errors=[
            {
                "code": "OPERATIONAL_ERROR",
                "type": type(exc).__name__,
                "message": str(exc),
            }
        ],
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            return _demo_command(args)
        if args.command == "validate":
            return _validate_command(args)
        if args.command == "inspect":
            return _inspect_command(args)
        if args.command == "run":
            return _run_command(args)
        if args.command == "verify":
            return _verify_command(args)
        if args.command == "schema":
            return _schema_command(args)
        if args.command == "replay":
            return _replay_command(args)
        if args.command == "loop":
            return _loop_command(args)
    except (PracticumError, OSError, ValueError) as exc:
        if getattr(args, "format", "text") == "json":
            sys.stdout.write(canonical_json(_error_payload(args.command, exc), pretty=True))
        else:
            print(f"practicum: error: {exc}", file=sys.stderr)
        return 2
    parser.error(f"unknown command {args.command!r}")
    return 2
