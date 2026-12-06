# Architecture

Practicum is open infrastructure for building, running, evaluating, and improving domain-specialized AI agents. The architectural goal is not to be another agent framework. It is to provide the executable environment, adapter, oracle, and evidence boundaries that specialized agents need when their output is real engineering work.

Terminology note: in v0.1 the internal **solver role** means the agent or model attempting a task. Practicum itself is the control plane around that role.

## Framework boundaries

The long-term architecture is organized around five boundaries:

| Boundary | Responsibility | v0.1 implementation |
|---|---|---|
| **DomainPack** | Domain tasks, fixtures, input artifacts, expectations, oracle wiring, and documentation. | Directory fixture suite such as `fixtures/infra-config`; plugin packaging API is roadmap work. |
| **Environment** | Isolated workspace, declared input files, and domain-tool access policy. | Copy of `input/` inside each evidence bundle workspace. Strong sandboxing is roadmap work. |
| **AgentAdapter** | Runs a mock solver, model endpoint, external coding CLI, or future domain agent through one provider contract. | `SolverProvider` interface plus mock, experimental OpenAI-compatible, and external CLI adapters. |
| **Oracle / verifier** | Decides correctness independently of the agent using domain rules or tools. | Infrastructure verifiers for Dockerfile, GitHub Actions, Kubernetes, and OpenTofu subsets. |
| **EvidenceBundle** | Portable record of inputs, patches, verdicts, hashes, runtime metadata, and replay instructions. | `evidence.json`, `report.md`, artifact copies, and provider-free replay. |

The important separation is that an agent can propose work, but it cannot declare that work correct.

## Implemented v0.1 control loop

```text
machine-readable task
  goal + declared inputs + hidden verifier expectations
             |
             v
copy input/ into isolated bundle workspace
             |
             v
+---------------------------------------------------+
| bounded agent/verifier loop                       |
|                                                   |
| provider-visible task view -> AgentAdapter         |
|                              |                    |
|                              v                    |
|                    unified diff proposal          |
|                              |                    |
|                              v                    |
|              safe transactional patch apply       |
|                              |                    |
|                              v                    |
|                    independent verifier           |
|                              |                    |
|                 pass or feedback for repair       |
+---------------------------------------------------+
             |
             v
evidence bundle + Markdown report + provider-free replay
```

External CLI agents follow the same contract indirectly: the provider invokes the agent inside a disposable copy, compares before/after file contents, converts permitted edits into a unified diff, and lets the normal runner/verifier path judge that patch.

## Design principles

1. **Proposal and judgement are separate roles.** A solver/agent may produce a patch and rationale. Only the verifier produces correctness evidence.
2. **The oracle is explicit.** `verify.expectations` lives in the task fixture and is included in evidence. It is not embedded in provider prompts by the runner.
3. **Mutation is local and narrow.** The only mutated candidate state is a copy below the run directory. Production mutation is outside the product boundary.
4. **Evidence is portable.** The bundle embeds the task specification, original inputs, final files, patches, verifier output, and artifact hashes.
5. **Offline behavior is a feature.** The deterministic mock, fixture suite, tests, and replay require no API key or network.
6. **Ecosystem compatibility beats vendor lock-in.** CLI, JSON schemas, Python API, filesystem artifacts, and provider interfaces are the stable seams.

## Components

### `task.py`

Loads and validates `task.yaml`. It enforces schema version, supported kind, safe input paths, unique expectation IDs, bounded iteration counts, and the presence of explanation and input files. Filesystem-backed tasks are distinguished from embedded evidence tasks.

### `models.py`

Defines the status enum and typed records shared across runner, providers, verifiers, evidence, and replay. `SolverTask` is the provider-visible view. It intentionally has no `expectations` field.

### `providers/`

A provider implements `propose(context) -> PatchProposal`. The context contains the isolated workspace, iteration number, maximum iterations, provider-visible goal, and failed verifier messages from the prior iteration.

Current implementations:

- `MockRepairProvider`: deterministic, offline, narrow rule-based transformations;
- `OpenAICompatibleProvider`: experimental HTTP adapter for explicitly configured OpenAI-compatible chat APIs;
- `ExternalCliProvider`: managed execution of Claude Code, Codex, or a trusted custom CLI inside a copied workspace, followed by diff extraction. Vendor-specific live success is not claimed until exercised and documented.

### `patch.py`

Parses a conservative unified-diff subset and applies it after validating all file entries. Safety policy rejects:

- absolute paths and drive-qualified paths;
- `..` or empty path components;
- backslash path ambiguity and non-portable Windows device/ADS/wildcard path components;
- symlink traversal;
- duplicate file entries;
- binary, rename, mode, and quoted exotic path forms;
- patches over 1 MiB or touching more than 100 files.

All patches are simulated before any write. This prevents a malformed multi-file patch from leaving a half-applied candidate due to patch syntax or context mismatch. Operating-system write failures can still partially complete at the final filesystem commit step; stronger transactional filesystem handling is future work.

### `runner.py`

The runner is the only component allowed to compose solver/agent and verifier. Its sequence is:

1. load task;
2. hash original `input/` manifest;
3. copy input to `workspace/` and `artifacts/input/`;
4. for each bounded iteration:
   - construct provider-visible context;
   - obtain proposal;
   - write proposal as a patch artifact;
   - apply it safely in the workspace;
   - independently verify the actual workspace;
   - pass failed check messages forward for repair;
5. copy final workspace to `artifacts/final/`;
6. re-hash original input and refuse evidence if it changed;
7. derive terminal status;
8. write `evidence.json` and `report.md`.

The runner does not execute configuration, shell snippets, cloud tools, cluster tools, or CI systems.

### `verifiers/`

The infrastructure verifier performs format-level validation plus machine-readable task expectations. Verifier implementations may share parsing utilities with the mock provider, but pass/fail decision logic is independent of provider rationale. See `verifier-contract.md`.

### `evidence.py`, `report.py`, `replay.py`

Evidence helpers define schema constants, environment facts, artifact hashing, and bundle loading. Reports are a human view over evidence, not the source of truth. Replay uses only bundle contents and the verifier implementation available in the current installation.

## Status derivation

The exact state mapping is:

```text
unsafe proposal                         -> unsafe_rejected
no successfully applied candidate       -> blocked
verification did not complete           -> verifier_failed (reason verifier_error)
verification completed, all pass        -> solved
verification completed, some pass       -> partially_solved
verification completed, zero pass       -> verifier_failed
```

Warnings do not affect pass/fail in v0.1 because all current checks are severity `error`. The model permits warning checks in later verifier versions.

## Determinism and reproducibility

The mock provider is deterministic for identical input bytes and task goals. Evidence bundles are not byte-identical across runs because they contain timestamps, durations, and unique run directory names. Replay is deterministic with respect to bundled artifacts and verifier code version; verifier semantic changes can change replay verdicts, so schema/versioning and golden replay tests are roadmap items.

## Boundary and non-goals

The architecture deliberately does not include autonomous production mutation, shell execution of repaired content, cloud/cluster mutation, credential brokering, leaderboard generation, or a guarantee that offline verification proves production correctness.

Independent offline verification increases confidence about declared constraints. It does not prove a configuration is operationally safe in every real environment.

