"""External coding-agent CLI provider.

The provider adapts interactive coding agents to the solver contract without
letting them write the runner's workspace directly.  Each iteration copies the
current candidate into a disposable workspace, invokes the configured agent
there, compares the result, and converts permitted file edits back into the
unified-diff proposal expected by the runner.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from ..errors import ProviderError
from ..models import PatchProposal
from ..patch import make_multi_file_update_patch
from .base import SolverContext, SolverProvider

_SUPPORTED_AGENTS = {"claude-code", "codex", "external"}
_TAIL_CHARS = 1200


def _tail(text: str, limit: int = _TAIL_CHARS) -> str:
    compact = text.strip()
    if len(compact) <= limit:
        return compact
    return compact[-limit:]


def _jsonable(value: Any) -> Any:
    try:
        json.dumps(value)
    except TypeError:
        return str(value)
    return value


class ExternalCLIProvider(SolverProvider):
    """Run an external coding agent against a disposable workspace copy.

    ``agent`` is one of ``claude-code``, ``codex``, or ``external``.  The
    first two use tested command-line shapes for their respective CLIs.  The
    ``external`` kind executes a caller-supplied trusted command template.  In
    every case the agent edits only a disposable copy; the runner still owns
    patch validation, application, verification, and evidence production.
    """

    def __init__(
        self,
        *,
        agent: str,
        command: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 300.0,
        max_budget_usd: float | None = None,
    ) -> None:
        if agent not in _SUPPORTED_AGENTS:
            raise ValueError(f"unsupported external agent {agent!r}")
        if agent == "external" and not command:
            raise ValueError("external provider requires --external-command")
        if timeout_seconds <= 0:
            raise ValueError("external timeout must be positive")
        if max_budget_usd is not None and max_budget_usd <= 0:
            raise ValueError("external max budget must be positive")
        self.agent = agent
        self.command = command
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_budget_usd = max_budget_usd
        self.name = {
            "claude-code": "external-claude-code",
            "codex": "external-codex",
            "external": "external-cli",
        }[agent]

    def propose(self, context: SolverContext) -> PatchProposal:
        if not context.workspace.is_dir():
            raise ProviderError("external provider requires an existing workspace directory")

        with tempfile.TemporaryDirectory(prefix="practicum-external-") as temp_name:
            temp_root = Path(temp_name)
            candidate = temp_root / "workspace"
            shutil.copytree(context.workspace, candidate, symlinks=True)

            prompt = self._prompt(context)
            task_json = temp_root / "solver-task.json"
            prompt_file = temp_root / "solver-prompt.md"
            last_message_file = temp_root / "last-message.txt"
            task_json.write_text(
                json.dumps(context.task.to_dict(), indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            prompt_file.write_text(prompt, encoding="utf-8")

            argv = self._argv(
                candidate=candidate,
                task_json=task_json,
                prompt_file=prompt_file,
                prompt=prompt,
                last_message_file=last_message_file,
            )
            try:
                completed = self._run_command(argv, candidate)
            except FileNotFoundError as exc:
                raise ProviderError(f"external agent executable is not installed or not on PATH: {argv[0]}") from exc
            except subprocess.TimeoutExpired as exc:
                raise ProviderError(f"external agent exceeded the {self.timeout_seconds:g}s timeout") from exc

            if completed.returncode != 0:
                detail = _tail(completed.stderr) or _tail(completed.stdout) or f"exit code {completed.returncode}"
                raise ProviderError(f"external agent failed: {detail}")

            diff, changed_files = self._diff_candidate(context, candidate)
            rationale = self._rationale(completed.stdout, last_message_file)
            cost = self._cost_usd(completed.stdout) if self.agent == "claude-code" else None
            metadata = {
                "agent": self.agent,
                "command_kind": self.agent,
                "model": self.model,
                "exit_code": completed.returncode,
                "changed_files": changed_files,
                "stdout_tail": _tail(completed.stdout),
                "stderr_tail": _tail(completed.stderr),
                "workspace_execution": "disposable-copy",
                "runner_patch_contract": "edits-converted-to-unified-diff",
            }
            return PatchProposal(
                diff=diff,
                rationale=rationale,
                provider=self.name,
                model=self.model,
                cost_usd=cost,
                metadata={key: _jsonable(value) for key, value in metadata.items() if value is not None},
            )


    def _run_command(self, argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        """Run a command and timeout the whole child tree, not just the wrapper.

        Windows agent CLIs are often launchers that spawn node/runtime children.
        Killing only the immediate child can leave descendants holding inherited
        pipes, causing communicate() to hang forever.  The timeout path therefore
        uses taskkill /T on Windows and a process-group kill on POSIX.
        """

        kwargs: dict[str, Any] = {
            "cwd": cwd,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True
        process = subprocess.Popen(argv, **kwargs)
        try:
            stdout, stderr = process.communicate(timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
            raise
        return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)

    def _prompt(self, context: SolverContext) -> str:
        feedback = "\n".join(f"- {item}" for item in context.verifier_feedback) or "- none yet"
        files = "\n".join(f"- {path}" for path in context.task.input_files)
        goal = json.dumps(context.task.goal, indent=2, sort_keys=True)
        return f"""You are acting as an external solver inside a disposable copied workspace.

Edit the files in the current working directory directly. Do not inspect or modify files outside this directory. Do not use git, network access, destructive commands, or the original fixture path. Do not create or delete task files in this v0.1 integration; modify existing declared input files only. When the repair is complete, stop.

Task ID: {context.task.task_id}
Kind: {context.task.kind}
Title: {context.task.title}
Summary: {context.task.summary}
Iteration: {context.iteration} of {context.max_iterations}

Solver-visible goal JSON:
```json
{goal}
```

Declared input files:
{files}

Prior independent-verifier feedback:
{feedback}

Important boundary: you are the solver. You do not decide whether the result passes. Make the smallest correct repair you can justify from the solver-visible goal and files.
"""

    def _argv(
        self,
        *,
        candidate: Path,
        task_json: Path,
        prompt_file: Path,
        prompt: str,
        last_message_file: Path,
    ) -> list[str]:
        if self.agent == "claude-code":
            args = [
                "claude",
                "-p",
                prompt,
                "--restricted",
                "--permission-mode",
                "acceptEdits",
                "--permission-prompts",
                "none",
                "--output-format",
                "json",
                "--no-session-persistence",
            ]
            if self.model:
                args.extend(["--model", self.model])
            if self.max_budget_usd is not None:
                args.extend(["--max-budget-usd", f"{self.max_budget_usd:.2f}"])
            return self._platform_argv(args)

        if self.agent == "codex":
            args = [
                "codex",
                "exec",
                "--skip-git-repo-check",
                "--ephemeral",
                "-C",
                str(candidate),
                "-s",
                "workspace-write",
                "-o",
                str(last_message_file),
            ]
            if self.model:
                args.extend(["-m", self.model])
            args.append(prompt)
            return self._platform_argv(args)

        assert self.command is not None
        replacements = {
            "workspace": str(candidate),
            "task_json": str(task_json),
            "prompt_file": str(prompt_file),
            "invocation_cwd": str(Path.cwd()),
        }
        argv: list[str] = []
        # POSIX shell parsing is correct on Unix-like systems but corrupts
        # ordinary Windows paths by treating backslashes as escapes.  On
        # Windows, keep quotes during splitting and remove only matching outer
        # quote characters afterwards.
        tokens = shlex.split(self.command, posix=os.name != "nt")
        for token in tokens:
            if os.name == "nt" and len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"}:
                token = token[1:-1]
            for key, value in replacements.items():
                token = token.replace("{" + key + "}", value)
            argv.append(token)
        if not argv:
            raise ProviderError("external command template produced an empty argv")
        return self._platform_argv(argv)

    @staticmethod
    def _platform_argv(argv: list[str]) -> list[str]:
        if os.name != "nt" or not argv:
            return argv
        executable = shutil.which(argv[0]) or argv[0]
        argv = [executable, *argv[1:]]
        if executable.lower().endswith((".cmd", ".bat")):
            return ["cmd.exe", "/c", *argv]
        return argv

    def _diff_candidate(self, context: SolverContext, candidate: Path) -> tuple[str, list[str]]:
        original_files = self._read_tree(context.workspace)
        candidate_files = self._read_tree(candidate)
        declared = set(context.task.input_files)

        missing = sorted(path for path in declared if path not in candidate_files)
        if missing:
            raise ProviderError(f"external agent deleted declared input file(s): {', '.join(missing)}")

        unexpected_original = sorted(
            path
            for path in original_files
            if path not in declared and candidate_files.get(path) != original_files[path]
        )
        if unexpected_original:
            raise ProviderError(
                "external agent modified undeclared pre-existing file(s): " + ", ".join(unexpected_original)
            )

        updates: dict[str, tuple[str, str]] = {}
        changed_files: list[str] = []
        for rel in sorted(declared):
            old_bytes = original_files.get(rel)
            new_bytes = candidate_files.get(rel)
            if old_bytes is None or new_bytes is None or old_bytes == new_bytes:
                continue
            try:
                old_text = old_bytes.decode("utf-8")
                new_text = new_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ProviderError(f"external agent changed non-UTF-8 declared input file {rel!r}") from exc
            updates[rel] = (old_text, new_text)
            changed_files.append(rel)

        if not updates:
            raise ProviderError("external agent completed but did not modify any declared input file")
        diff = make_multi_file_update_patch(updates)
        if not diff.strip():
            raise ProviderError("external agent edits produced an empty patch")
        return diff, changed_files

    @staticmethod
    def _read_tree(root: Path) -> dict[str, bytes]:
        result: dict[str, bytes] = {}
        for path in sorted(root.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                raise ProviderError(f"external provider does not support symlinked workspace entry {rel!r}")
            result[rel] = path.read_bytes()
        return result

    def _rationale(self, stdout: str, last_message_file: Path) -> str:
        if self.agent == "codex" and last_message_file.is_file():
            message = _tail(last_message_file.read_text(encoding="utf-8", errors="replace"))
            if message:
                return message
        if self.agent == "claude-code":
            try:
                payload = json.loads(stdout)
            except json.JSONDecodeError:
                payload = None
            if isinstance(payload, dict) and isinstance(payload.get("result"), str) and payload["result"].strip():
                return _tail(payload["result"])
        output = _tail(stdout, 500)
        return output or "External coding agent edited the disposable candidate workspace; the runner converted permitted edits into a unified diff."

    @staticmethod
    def _cost_usd(stdout: str) -> float | None:
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        value = payload.get("total_cost_usd")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        return None
