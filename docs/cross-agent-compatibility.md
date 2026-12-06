# Cross-agent compatibility

Practicum is intentionally CLI-first. The compatibility boundary is not a vendor plugin and not a chat transcript convention. It is a small set of typed Python operations, versioned JSON objects, schema files, explicit exit codes, and filesystem artifacts.

## Contract layers

1. **CLI** — universal interface for shell-capable agents, CI, and humans.
2. **Typed Python API** — `inspect_task`, `validate_task`, `verify_workspace`, `run_task`, `run_suite`, and `replay_bundle` exported from `practicum`.
3. **Versioned JSON contracts** — schemas in `schemas/` and packaged under `practicum/schemas/`.
4. **Filesystem evidence** — evidence bundles and replay output that can be copied and inspected without provider access.
5. **Optional future adapters** — MCP or vendor plugins may wrap these operations later, but they are not required for basic use.

## External solver loop

An external coding agent is a solver provider even if it never imports Practicum as a Python package:

```bash
practicum inspect --task fixtures/infra-config/dockerfile-latest-no-user --role solver --format json
```

The agent reads `result.input_root` and `result.input_files`, copies those files into its own isolated workspace, edits the copy, and then asks the independent verifier for a judgement:

```bash
practicum verify \
  --task fixtures/infra-config/dockerfile-latest-no-user \
  --workspace /path/to/copied-candidate-workspace \
  --format json
```

The verifier does not care which agent edited the workspace. It checks the artifact. A failed result is feedback, not a final judgement of the agent.

## Managed external-agent execution

The manual loop above is the vendor-neutral floor. Practicum also includes a managed provider that executes an installed coding-agent CLI for each solver iteration:

```bash
practicum run --task fixtures/infra-config/dockerfile-latest-no-user --provider claude-code
practicum run --task fixtures/infra-config/dockerfile-latest-no-user --provider codex
practicum run --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider external \
  --external-command "python "{invocation_cwd}/examples/fake_external_agent.py" --workspace "{workspace}""
```

For every iteration the provider:

1. copies the current candidate workspace into a provider-private temporary directory;
2. writes solver-visible task JSON and a prompt outside that candidate root;
3. invokes Claude Code, Codex, or the trusted custom command with the disposable copy as the working workspace;
4. compares before/after file contents;
5. rejects deleted declared inputs or edits to undeclared pre-existing files;
6. converts edits to declared input files into a unified diff; and
7. returns that diff to the normal runner, which applies and verifies it once.

Added scratch files are ignored because they are outside the declared task artifact contract. This is a v0.1 simplification, not a general workspace-semantics guarantee. The external command template is trusted local execution; it is not a sandbox. Claude Code is invoked with restricted, non-interactive, edit-accepting print mode. Codex is invoked in ephemeral workspace-write execution mode without enabling automatic approval or dangerous sandbox bypass. Exact CLI behavior can change across vendor versions, so a live smoke test is required before claiming support in a particular deployment environment.

## Role boundary

`inspect --role solver` omits verifier expectations. `author` and `verifier` roles include them. This separation is protocol hygiene only. It is not a sandbox: any process that can read the fixture directory can read `task.yaml` directly. A host that needs evaluation isolation must mount only solver-visible files into the solver environment and run verification in a separate environment.

## Harness compatibility position

| Consumer | Supported path | Status |
|---|---|---|
| Claude Code | managed `--provider claude-code` adapter or manual shell/CLI | adapter implemented; local CLI contract implemented; live behavior depends on installed CLI/auth/model and must be smoke-tested in each release environment |
| Codex CLI | managed `--provider codex` adapter or manual shell/CLI | adapter implemented; local CLI contract implemented; live behavior depends on installed CLI/auth/model and must be smoke-tested in each release environment |
| Trusted custom CLI agents | managed `--provider external --external-command ...` adapter | implemented and covered by offline end-to-end tests |
| Devin | shell/CLI + `AGENTS.md` | CLI contract implemented; no dedicated vendor adapter yet |
| OpenHands | shell/CLI or Python API | CLI contract implemented; no dedicated integration adapter yet |
| Gemini CLI / open-source CLIs | shell/CLI or custom external command | CLI contract implemented; generic external adapter available; dedicated preset not implemented |
| CI systems | shell/CLI + JSON schemas | implemented |
| MCP clients | future thin adapter over the same API | planned, not implemented |

This table deliberately does not claim vendor certification. “Implemented adapter” means Practicum can construct and execute the documented non-interactive command shape, isolate the workspace copy, extract edits, and verify the result. It does not mean Anthropic, OpenAI, or any other vendor certifies the integration. Authentication, model availability, CLI behavior, cost, and sandbox semantics remain operator responsibilities.

## Acceptance checklist

Before claiming a release is cross-agent compatible, verify:

- clone → install → offline tests pass without credentials;
- `--format json` emits exactly one JSON object on stdout;
- CLI output validates against the relevant schema;
- solver-role inspection omits oracle expectations;
- author/verifier inspection includes oracle expectations;
- an externally edited copied workspace can be scored by `verify`;
- the generic external provider converts edits in a disposable workspace into a valid patch and the runner applies it exactly once;
- any release note or README claiming live Claude Code/Codex operation is backed by a fresh smoke run using the pinned/current CLI versions;
- replay passes without provider, network, or mutable source fixture;
- the project remains usable with no vendor-specific hidden directory;
- every claimed integration is either tested or labeled planned/untested.

Current v0.1 implementation status: the CLI primitives, typed API, schema files, JSON envelope, and offline regression tests exist. Vendor-specific hosted-agent behavior is not yet independently certified.
