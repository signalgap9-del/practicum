# Training Loop Architecture

## Purpose

Extend Practicum from patch verification into the full machinery around the model:
run tasks, collect failures, post-train, gate on evals, serve, measure improvement.
The product is not any single backend. The product is the **data contract between stages**.

## Design rules (non-negotiable)

1. **The spine is the contract.** Schemas for failure taxonomy, training examples,
   eval reports, and serving checkpoints come first. Backends plug into the spine.
2. **Narrow ports, few implementations.** One small `Protocol` per backend type.
   No plugin framework, no registry magic beyond a plain dict. Every abstraction
   must pay for itself in under 30 lines.
3. **Serving has exactly one adapter: OpenAI-compatible endpoints.** vLLM, SGLang,
   RunPod, Modal, Together all expose this. Provider differences live in config,
   never in code.
4. **Offline-first invariant is unchanged.** Default implementations are local mocks
   that run in CI without GPUs, network, or API keys — same pattern as the existing
   deterministic mock provider. Real backends (vllm, tinker, e2b) are optional
   extras, lazily imported inside factory functions. The core package gains no
   heavyweight dependency.
5. **Evidence is embedded at every stage.** Training data provenance, eval reports,
   and serving configs are hashed into evidence artifacts so every improvement
   claim is replayable. A pass count is never evidence of model intelligence.
6. **Safety boundary is unchanged.** No autonomous production mutation, no cloud
   apply, no secret handling. Cloud backends receive only task content the user
   explicitly exports.

## The loop

```
run tasks (existing runner)
  -> collect + classify failures (evidence -> failure taxonomy schema)
  -> build post-training dataset (dataset schema, provenance-hashed)
  -> train (TrainingBackend; default: local mock, real: TRL/unsloth/tinker)
  -> gate (EvalBackend; default: local mock, real: inspect_ai pass^k regression)
  -> serve (ServingBackend; OpenAI-compatible endpoint: local vllm or cloud)
  -> wire as solver provider (existing providers/ seam)
  -> measure delta on golden suite, hash everything into evidence
```

## Backend ports (see src/practicum/loop/ports.py)

- `SandboxBackend` — isolated execution. Reference impl: local subprocess/docker.
  Optional shims: microsandbox, e2b. One exec interface; no vendor marriage.
- `TrainingBackend` — dataset in, checkpoint ref out. Mock default.
- `EvalBackend` — endpoint + golden suite in, scored report out. Mock default.
- `ServingBackend` — checkpoint ref in, OpenAI-compatible endpoint handle out.
  This is the only serving adapter; RunPod et al. are config variants.

## Implemented slice 1 contract

Slice 1 is offline control-plane wiring only. It does not train weights, execute
generated shell commands, open sockets, or make a model-quality claim. The
implemented path is:

```text
evidence bundles
  -> solver-visible traces (oracle expectations are stripped again here)
  -> classified FailureRecord objects
  -> verification-filtered positive and correction TrainingExample rows
  -> dataset.json with provenance
  -> MockTrainingBackend digest-only CheckpointRef
  -> candidate endpoint + regression-gated EvalReport
  -> promote or discard decision
  -> loop-evidence.json digest chain
```

Important enforcement details:

- Training prompts are reconstructed from the provider-visible solver view. Even
  though replay evidence embeds the author/verifier task spec, `verify` and its
  expectations are not copied into training rows.
- Positive rows are normalized to a patch from the original input artifact tree
  to the verifier-passed final artifact tree. They do not use intermediate
  bounded-repair diffs as if those were standalone answers.
- Correction rows pair the first rejected completion (which was made against the
  original input) with that normalized verifier-passed final patch. Later
  iteration failures are recorded for taxonomy evidence but are not pretending to
  be same-context preference pairs.
- Exact duplicate rows are removed after content addressing. Source trace and
  evidence digests remain in dataset provenance.
- Train/eval separation is enforced at task-id granularity before any training
  backend is invoked. An overlap raises `LoopContaminationError`; eval data must
  never be trained on.
- The pipeline recomputes the strict pass^k improvement gate from measured
  scores. It does not trust a backend-supplied `passed` boolean.
- A candidate is promoted only on strict improvement over the explicit baseline
  (plus the configured minimum delta). Otherwise serving is shut down and the
  checkpoint is marked discarded.

The mock path writes five small artifacts: `failures.json`, `dataset.json`,
`checkpoint.json`, `eval-report.json`, and `loop-evidence.json`. Versioned JSON
schemas for these public contracts live in both schema mirrors. `loop-evidence`
records artifact hashes plus dataset, checkpoint, eval-report, suite, and config
digests so later improvement claims can be replayed without trusting memory or
console output.

Minimal API shape:

```python
from practicum.loop import MockEvalBackend, run_training_loop

result = run_training_loop(
    evidence_paths=["/path/to/run/evidence.json"],
    golden_suite_path="/path/to/disjoint-golden-suite",
    out_dir="/path/to/loop-output",
    base_model="mock-base/v0",
    baseline_scores={"pass_at_k": 0.50},
    eval_backend=MockEvalBackend(pass_at_k=0.75),
)
```

`MockEvalBackend` scores are explicit fixtures. They prove that gate wiring works;
they are not eval results and must never be quoted as model performance.

## Real backend adapters (implemented)

`practicum.loop.backends` ships the production-side implementations behind the
same narrow ports, stdlib-only in the core package:

- `OpenAISuiteEvalBackend` — the real eval gate. Runs the golden suite through
  the actual solver path against any OpenAI-compatible endpoint and measures
  pass^k = fraction of tasks solved in at least one of k independent attempts.
  Attempt evidence digests are threaded into the report.
- `VLLMServingBackend` — spawns `vllm serve` (speculative/prefix-caching flags
  in config, not code) or health-checks an external endpoint; `shutdown` owns
  process cleanup so discarded candidates never leak GPUs.
- `SubprocessTrainingBackend` — orchestrates an external trainer command
  (torch/trl live in the pod environment, never in this package) and digests
  the output directory into a content-addressed `CheckpointRef`.

The `practicum loop` CLI runs the whole control plane offline with mocks by
default, or real backends with `--backend-config runpod/loop-backend-config.json`.
The RunPod executable bundle (trainers, serve script, pinned environment,
step-by-step runbook) lives in `runpod/`; component rationale lives in
`docs/component-selection.md`.

## Slice plan

1. Slice 1: spine schemas + one full mock path through the loop, offline, in CI. **Implemented.**
2. Slice 2: real local path — TRL/unsloth fine-tune of a small open-weight model,
   inspect_ai gate, vllm serving, wired as a Practicum solver provider.
3. Slice 3: cloud variants (RunPod serving, remote sandboxes) as config-only diffs.
