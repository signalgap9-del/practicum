# Practicum

**Open research infrastructure for verifiable AI agents acting in consequential domains.**

The central claim of this project: an agent is only as dependable as the independence of the machinery that checks it. Practicum is a control plane built on that claim — the solver proposes actions but never decides correctness; machine-readable verifiers judge outcomes; evidence bundles make every decision inspectable, shareable, and replayable; and verified outcomes become post-training signal, so evaluation and improvement are one loop rather than two pipelines. A domain pack defines executable tasks and independent oracles; an agent adapter runs an agent/model in an isolated workspace under that contract. Beyond the harness itself, the project researches the structure that makes verification possible at all: **operational ontologies** — typed objects, actions, and constraints that define what an agent may do and what evidence must exist — grounded in knowledge-representation theory and the math-and-literature discipline documented in `docs/`.

The first implemented domain slice targets **infrastructure configuration repair**: an agent proposes a unified diff, the patch is applied only to an isolated copy, independent verifiers decide correctness, and the run emits a portable evidence bundle. Internally, the **solver role** means any agent/model attempting the task; it is not the product identity.

Practicum is not merely a benchmark harness and not only an infrastructure-repair tool. Infrastructure is the first executable wedge because it has meaningful offline oracles. The larger project direction is specialized agents in domains where tools can check claims: infrastructure, defensive security validation, reverse-engineering analysis in controlled environments, inference-system operation, chip/EDA verification, market simulation, and eventually scientific/biomedical workflows. Those later domains are roadmap directions, not current coverage.

The center of the project is the executable improvement loop:

```text
DomainPack → isolated Environment → AgentAdapter → artifact/patch proposal
           → independent domain oracle → EvidenceBundle → replay → improvement
```

> **Boundary:** Practicum performs patch generation and offline validation only. It does not mutate production systems, apply cloud changes, contact a cluster, push branches, or execute generated shell commands.

## At a glance

| | |
|---|---|
| **Status** | Alpha v0.1 — core loop, evidence, replay, and post-training spine implemented |
| **First domain slice** | Infrastructure configuration repair (GitHub Actions, Dockerfile, Kubernetes, OpenTofu/Terraform) |
| **Fixture suite** | 8 offline repair tasks; deterministic mock provider exercises the harness with no API keys |
| **Runtime** | Python 3.11+, single `pip install -e .`, no network required for demo/tests/replay |
| **Hard boundary** | Patch generation + offline validation only — never production mutation |
| **License** | Apache-2.0 |

```mermaid
flowchart LR
    DP[DomainPack<br/>tasks + fixtures + expectations] --> ENV[Isolated workspace<br/>copied inputs only]
    ENV --> AA[AgentAdapter<br/>mock / endpoint / external CLI]
    AA -->|unified diff| ORA[Independent oracle<br/>domain verifiers]
    ORA -->|checks + verdict| EB[EvidenceBundle<br/>hashes, patches, replay spec]
    EB --> RP[Replay<br/>re-verify without provider]
    EB --> LP[Improvement loop<br/>filtered SFT / correction DPO / pass^k gates]
    LP -.-> AA
```

The solver proposes; only the verifier disposes. The solver never sees verifier expectations, never writes outside the copied workspace, and never decides correctness.


Documentation map

The depth of the project lives in `docs/` — each document is evidence-backed with primary sources and explicit boundaries.

| Document | Contents |
|---|---|
| [docs/c4-architecture.md](docs/c4-architecture.md) | Visual architecture: system context, container, and component views |
| [docs/training-loop-architecture.md](docs/training-loop-architecture.md) | The post-training control plane: evidence → datasets → training → pass^k promotion |
| [docs/agent-posttraining-applied.md](docs/agent-posttraining-applied.md) | How agents actually learn from trajectories — verification-filtered SFT, correction-pair DPO, RLVR mechanics, distillation |
| [docs/ontology-grounded-environments.md](docs/ontology-grounded-environments.md) | Oracle infrastructure mechanics — NIST OntoSTEP/QIF, SHACL-as-oracle, MCP+ontology access, Palantir action-type pattern |
| [docs/ontology-engineering-foundations.md](docs/ontology-engineering-foundations.md) | The formal theory — existential rules, ontology-mediated query answering, certain answers, bitemporal/provenance/uncertainty modeling |
| [docs/scientific-industrial-ai-landscape.md](docs/scientific-industrial-ai-landscape.md) | Primary-source research landscape — computational lithography, metrology, process optimization, certifiable manufacturing AI, materials inverse design, biomanufacturing control, scientific-agent benchmarks |
| [docs/equipment-ml-and-palantir-pattern.md](docs/equipment-ml-and-palantir-pattern.md) | Equipment-domain ML direction and why the next wedge is virtual process/experiment optimization |
| [docs/moe-posttraining-plan.md](docs/moe-posttraining-plan.md) | Dense-vs-MoE training tracks, MoE routing hazards, agent-workload serving priorities |
| [docs/component-selection.md](docs/component-selection.md) | Backend component rationale (vLLM serving, subprocess training, TRL trainers) |
| [docs/security-model.md](docs/security-model.md) | Trust boundaries, isolation semantics, and what the harness does and does not defend against |
| [docs/cross-agent-compatibility.md](docs/cross-agent-compatibility.md) | Exact external-agent contract and acceptance checklist |
| [docs/math-and-literature-map.md](docs/math-and-literature-map.md) | Implementation constitution — every component names its mathematics and verified primary literature |
| [docs/semiconductor-equipment-standards.md](docs/semiconductor-equipment-standards.md) | SEMI standards map — SECS/GEM control channel vs EDA data channel, E120/E125/E164 equipment ontology scaffold, precision requirements |
| [docs/semiconductor-equipment-ai-evidence.md](docs/semiconductor-equipment-ai-evidence.md) | Production evidence map — APC/FDC patents, deployed multivariate SPC, chamber matching, wet-process optimization physics, oracle-grade simulators, RL deployment reality |
| [ROADMAP.md](ROADMAP.md) | Domain expansion sequence and milestones |
| [CHANGELOG.md](CHANGELOG.md) | Version history |

Quickstart

Requires Python 3.11+.

```bash
python -m venv .venv
```

Activate it:

```powershell
# Windows PowerShell
.venv\Scripts\Activate.ps1
```

```bash
# Unix-like shell; use .venv/Scripts/activate in Git Bash on Windows
source .venv/bin/activate
```

Install and test locally:

```bash
python -m pip install -e .[test]
python -m pytest
```

Run the offline demo:

```bash
practicum demo
```

No API key or network access is needed for the demo, fixtures, tests, or replay.

Representative demo output:

```text
practicum demo: status=solved
task=dockerfile-latest-no-user iterations=1
evidence=.practicum/demo/dockerfile-latest-no-user-.../evidence.json
report=.practicum/demo/dockerfile-latest-no-user-.../report.md
The deterministic mock proposed a patch; the independent verifier decided the result.
```

Run one fixture or the whole suite:

```bash
practicum run --task fixtures/infra-config/dockerfile-latest-no-user
practicum run --suite fixtures/infra-config
```

Useful outputs are written below `.practicum/` by default. Use `--out <dir>` to choose another location. The `run` command exits nonzero unless every task is `solved`; `--no-fail` is available for artifact-generation exploration.

Replay a bundle:

```bash
practicum replay .practicum/demo/<bundle-directory>
```

Replay validates artifact hashes, recomputes the bundled input hash, reconstructs the embedded task specification, and reruns the independent verifier against `artifacts/final`. It does not invoke the original solver or provider.

CLI

```text
practicum demo [--out DIR] [--format text|json]
practicum validate --task TASK_DIR [--format text|json]
practicum inspect --task TASK_DIR --role solver|author|verifier [--format text|json]
practicum run --task TASK_DIR [--out DIR] [--provider mock|openai-compatible|claude-code|codex|external] [--max-iterations N] [--format text|json]
practicum run --suite SUITE_DIR [--out DIR] [--provider mock|openai-compatible|claude-code|codex|external] [--max-iterations N] [--format text|json]
practicum verify --task TASK_DIR --workspace WORKSPACE [--out DIR] [--format text|json]
practicum schema list [--format text|json]
practicum schema print SCHEMA_ID
practicum replay EVIDENCE_BUNDLE [--out DIR] [--format text|json]
```

`--format json` writes exactly one `practicum.cli-result/v1alpha1` object to stdout; human-readable progress stays in text mode. Exit codes are intentionally small and scriptable:

| Exit code | Meaning |
|---:|---|
| `0` | The command-specific correctness contract succeeded (`solved`, `all_solved`, verification passed, replay passed, or valid inspection/validation). |
| `1` | The command ran but the correctness contract did not succeed. Read the JSON `result` for the exact status. |
| `2` | Invalid input, unsafe operational failure, or an internal error before a trustworthy result exists. |

`--no-fail` remains available for artifact exploration: it can force a shell exit of `0`, while the JSON `ok` field still records whether the correctness contract succeeded.

An experimental OpenAI-compatible adapter is available but never required:

```bash
practicum run --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider openai-compatible \
  --openai-base-url http://127.0.0.1:11434/v1 \
  --openai-model your-local-model
```

There is no default commercial endpoint and no embedded credential. If a deployment needs a bearer token, `--openai-api-key-env NAME` names an environment variable; the value is never written to evidence.

Use from coding agents

Practicum is CLI-first and vendor-neutral. Claude Code, Devin, Codex-style tools, OpenHands, shell scripts, CI jobs, and custom local agents can all use the same contract without a vendor-specific plugin. Removing every vendor-specific hidden directory still leaves the project fully usable.

```mermaid
flowchart LR
    A[External agent] --> B[inspect --role solver --format json]
    B --> C[Copy declared input files into an isolated workspace]
    C --> D[Edit files or produce a unified diff]
    D --> E[verify --task TASK --workspace WORKSPACE --format json]
    E --> F{Verifier verdict}
    F -->|pass| G[Evidence/report or human review]
    F -->|fail| D
```

Managed external-agent execution is also available. The provider copies the candidate workspace, invokes the coding agent only inside that disposable copy, compares before/after file contents, converts permitted edits into a unified diff, and then lets the normal runner apply and verify that patch once:

```bash
# Claude Code CLI installed and authenticated locally
practicum run --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider claude-code \
  --external-max-budget-usd 0.50

# Codex CLI installed and authenticated locally
practicum run --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider codex

# Trusted custom agent command; placeholders are optional
practicum run --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider external \
  --external-command "python "{invocation_cwd}/examples/fake_external_agent.py" --workspace "{workspace}""
```

The custom command is a trusted local command template, not a sandbox. Prefer the named Claude Code/Codex adapters when available: they use non-interactive modes and workspace-scoped execution settings. The generic external contract is covered by offline tests; live behavior still depends on the installed agent version, authentication, model access, and budget. The evidence records provider metadata and redacted output tails, but does not embed API keys.

Manual external-solver loop:

```bash
practicum inspect --task fixtures/infra-config/dockerfile-latest-no-user \
  --role solver --format json

# The agent copies the declared input files into its own workspace and edits there.
practicum verify \
  --task fixtures/infra-config/dockerfile-latest-no-user \
  --workspace /path/to/copied-candidate-workspace \
  --format json
```

The solver-role inspection omits verifier expectations. This is protocol hygiene, not a sandbox: a process that can read the original fixture can also read `task.yaml`. True evaluation isolation requires the host to mount only solver-visible inputs into the solver environment and run verification elsewhere.

Versioned JSON Schemas live in `schemas/` and are also packaged with the wheel. `practicum schema list` shows identifiers; `practicum schema print cli-result` prints a raw schema for a consumer. The current schemas are alpha contracts: required keys and version markers are stable, while some nested objects remain intentionally permissive until the v0.2 hardening milestone. See `docs/cross-agent-compatibility.md` for the exact external-agent contract and acceptance checklist.

Architecture

Visual architecture (C4 system context / container / component views) is in [docs/c4-architecture.md](docs/c4-architecture.md); the applied guide to how agents actually learn from trajectories — verification-filtered SFT, correction-pair DPO, RLVR/GRPO mechanics, distillation — is in [docs/agent-posttraining-applied.md](docs/agent-posttraining-applied.md). The oracle-infrastructure research synthesis — NIST OntoSTEP/STP2OWL/QIF, SHACL-as-oracle, MCP+ontology access patterns, the Palantir action-type pattern — is in [docs/ontology-grounded-environments.md](docs/ontology-grounded-environments.md). The scientific and industrial AI research landscape — computational lithography, metrology, process optimization, certifiable manufacturing AI, materials inverse design, biomanufacturing control, and scientific-agent benchmarks — is in [docs/scientific-industrial-ai-landscape.md](docs/scientific-industrial-ai-landscape.md). The formal theory behind the ontology work — existential rules, ontology-mediated query answering, bitemporal/provenance/uncertainty modeling, and operational-ontology architecture — is in [docs/ontology-engineering-foundations.md](docs/ontology-engineering-foundations.md).

Practicum is organized around five boundaries. In v0.1 they are implemented through fixture suites, provider interfaces, verifier interfaces, and evidence bundles; a plugin-oriented `DomainPack` packaging API is a roadmap item rather than a finished public extension point.

| Boundary | Responsibility |
|---|---|
| **DomainPack** | Groups domain tasks, fixtures, input artifacts, expectations, and oracle/verifier wiring. |
| **Environment** | Copies inputs into an isolated workspace and exposes only the files/state the agent is allowed to use. |
| **AgentAdapter** | Runs a mock, model endpoint, external coding CLI, or future domain agent through one provider contract. |
| **Oracle / verifier** | Uses domain rules or tools to decide correctness independently of the agent. |
| **EvidenceBundle** | Captures hashes, patches, verifier results, runtime metadata, and replay instructions as portable artifacts. |

```text
fixtures/infra-config/<task>/
  task.yaml          machine-readable goal, constraints, verifier expectations
  explanation.md     human explanation
  input/             broken configuration files, copied before every run

src/practicum/
  task.py            fixture schema loading/validation
  providers/         solver proposal interface, deterministic mock, HTTP adapter
  patch.py           conservative unified-diff parser/applier with path safety
  runner.py          isolation, solver loop, bounded repair, status assignment
  verifiers/         independent type-specific validators and expectations
  evidence.py        bundle schema, artifact integrity, environment/cost shape
  replay.py          provider-free re-verification
  report.py          human-readable Markdown reports
  cli.py             command-line surface
```

The runner copies `input/` into `<bundle>/workspace` before the solver is invoked. Providers receive a redacted task view that excludes verifier expectations. They return only a unified diff. The runner applies it transactionally inside the copied workspace, then calls the verifier. Verification feedback may be given to the solver for a bounded number of iterations, but the verifier remains the only correctness oracle.

Original fixture inputs are hashed before and after the run. Evidence records `input.source_unchanged`; a mismatch is a hard runner error, not a warning.

Status semantics

Terminal statuses are exact and contractual:

| Status | Meaning |
|---|---|
| `solved` | Verification completed and **every** applicable required verifier check passed. |
| `partially_solved` | Verification completed; at least one required check passed and at least one failed. This is not success. |
| `verifier_failed` | No correctness credit was granted: either verification completed with **zero** passing required checks, or verification could not complete. Evidence distinguishes the reason (`verifier_error` versus a zero-score completed verification). |
| `blocked` | No candidate patch was successfully applied, so no independently verifiable final state exists. |
| `unsafe_rejected` | A proposal attempted an absolute path, parent traversal, symlink traversal, oversized patch, or otherwise crossed the workspace safety boundary. The run halts immediately; no later candidate is trusted. |

Malformed patches that do not cross a safety boundary are ordinary apply errors. If no earlier candidate exists they lead to `blocked`; if an earlier candidate exists, final status still describes that actual workspace after bounded repair.

Agent/solver boundary

A solver provider implements one operation:

```python
propose(context) -> PatchProposal
```

The provider may read the isolated workspace and provider-visible goal. It must return a unified diff. It must not:

- write files directly as its official output path;
- inspect verifier expectations through the solver contract;
- execute the configuration under repair;
- contact production systems;
- decide or declare correctness.

The in-process Python interface is a **trust boundary for composition**, not a sandbox against malicious native code. Strong process/container isolation is a later milestone. See `docs/security-model.md`.

Verifier contract

A verifier implements:

```python
verify(task, workspace) -> VerificationResult
```

It receives the complete machine-readable task, including expectations, and returns evidence-producing `CheckResult` objects. It never mutates the workspace and never calls the solver.

The v0.1 infrastructure verifier includes:

- GitHub Actions: safe YAML parsing with literal `on`, root shape, required `name`/`on`/`jobs`, job `runs-on` and step shape;
- Dockerfile: instruction parsing, first `FROM`, execution instruction, no implicit/explicit `latest`, no `ADD`, final non-root `USER`;
- Kubernetes: multi-document YAML, `apiVersion`/`kind`/`metadata.name`, workload container name/image shape, plus relational/service/security/resource expectations;
- OpenTofu/Terraform: a deliberately small offline HCL subset parser for blocks, attributes, labels, strings, numbers, booleans, lists, objects, comments, and simple references.

The HCL parser is not a substitute for `tofu validate`; it is an offline structural oracle suitable for these small fixtures.

Evidence and replay

Every run writes a bundle containing:

```text
evidence.json
report.md
artifacts/input/...       immutable copy of original inputs
artifacts/final/...       final candidate files
artifacts/iterations/*.patch
workspace/                isolated working copy used during the run
```

`evidence.json` records, among other fields:

- task specification embedded for replay;
- input file manifest and file-set SHA-256;
- unified diff text and SHA-256 for every iteration;
- provider rationale and redacted metadata;
- apply status and changed files;
- every verifier check with evidence;
- terminal status and exact outcome reason;
- timing measurements and a null-preserving cost placeholder model;
- artifact paths, sizes, and hashes;
- non-secret Python/platform environment facts.

Replay writes `replay.json` and `replay-report.md`. A replay passes only when artifact integrity, input hash, verifier completion, and status consistency all hold.

Fixture suite

The initial suite contains eight small but realistic repair tasks:

| Kind | Tasks |
|---|---|
| GitHub Actions | missing permissions/timeout; misspelled `runs_on` plus deployment controls |
| Dockerfile | latest/root repair; `ADD` and missing command repair |
| Kubernetes | image/security/resources repair; cross-object Service selector mismatch |
| OpenTofu/Terraform | missing version constraints; world-open SSH ingress restriction |

These are regression fixtures for the harness. They are not a benchmark scoreboard and must not be quoted as model performance. In local validation the deterministic rules solve all eight because the fixtures were designed around those rules; independent verification still decides each result.

Why it exists

Applied agent systems often fail at the seam between a plausible model answer and a safe engineering decision. Practicum exists to make that seam explicit:

- solvers may propose changes, but cannot mark themselves correct;
- verifiers are independent and machine-readable;
- patches are confined to copied inputs;
- failures produce actionable evidence rather than a pass/fail shrug;
- replay can re-check a bundle without the original model, provider, API key, or network.

The deterministic mock provider is intentionally narrow. It exists to exercise the harness offline. It is not presented as intelligence or as a quality measurement.

A slice-1 post-training control-plane spine is also implemented under `practicum.loop`: evidence bundles become solver-visible traces, classified failures, verification-filtered positive/correction datasets, digest-only mock checkpoints, strict pass^k promotion gates, and replayable loop evidence. Real backend adapters (`loop/backends/`: live-endpoint eval, vLLM serving, subprocess training) and a copy-pasteable GPU bundle (`runpod/` with runbook, TRL trainers, pinned environment) are included; component rationale is in `docs/component-selection.md`. Mock fixture scores remain wiring tests, never model-quality claims. Slice-2 preparation — dense-vs-MoE tracks (Mistral Small 24B vs Qwen3-30B-A3B), MoE routing hazards, and agent-workload serving priorities — is in `docs/moe-posttraining-plan.md` with validated profiles in `examples/loop-configs/`. See `docs/training-loop-architecture.md`.

Ecosystem integration posture

The project is designed to be useful to AI engineers and startups without tying itself to one model vendor or one coding agent:

- **Bring your own agent.** Claude Code, Codex, OpenHands-style tools, other CLI agents, CI jobs, and custom harnesses can use the shell/JSON contract. The provider layer can also execute Claude Code, Codex, or a trusted custom CLI against a disposable workspace copy and convert its edits back into the runner's patch contract.
- **Bring your own model.** The provider seam is intended for OpenAI-compatible APIs, local serving engines such as vLLM/SGLang/Ollama, Hugging Face-hosted or downloaded models, and post-training experiments. Only the mock and an experimental OpenAI-compatible adapter exist in the current slice; the rest are integration targets, not supported claims.
- **Bring your own oracle.** Domain packs should wrap real tools — tests, simulators, static analyzers, EDA flows, market simulators, laboratory protocol validators, serving measurements — rather than asking a model to grade itself.
- **Emit portable evidence.** JSON schemas, exit codes, evidence bundles, and replay are the interoperability layer. MCP servers, IDE plugins, hosted dashboards, or Hugging Face datasets/spaces can be thin adapters over that layer later.

The project will not claim an integration until it has been exercised. “Compatible” currently means CLI/API/filesystem-contract compatible, not certified by any vendor.

Limitations

Important v0.1 limitations:

- no sandbox against malicious in-process provider code;
- no container execution, cloud validation, cluster validation, `tofu plan/validate`, or real CI execution;
- unified diff support is conservative: UTF-8 text, no binary patches, renames, mode changes, or quoted exotic paths; patched files are normalized to LF;
- HCL support is a small subset, not full Terraform/OpenTofu syntax;
- cost accounting is a placeholder unless a provider reports real cost; no vendor pricing is estimated;
- timestamps and wall-clock durations make evidence files non-byte-identical across runs even though mock solver decisions are deterministic;
- the packaged demo uses a small embedded copy of one fixture; the full suite remains source-tree/data-pack input rather than installed package data.

Roadmap

Near-term milestones are documented in `ROADMAP.md`: stronger patch compatibility, external verifier adapters, process isolation, solver-pack schema hardening, replay fixtures, and release infrastructure. The roadmap intentionally excludes autonomous production mutation.

Contributing and governance

See `CONTRIBUTING.md`, `GOVERNANCE.md`, `MAINTAINERS.md`, and `SECURITY.md`. The project uses Apache-2.0 (`LICENSE`). Changes should include tests and documentation when they alter contracts; verifier or evidence schema changes require particular care because they affect replay compatibility.
