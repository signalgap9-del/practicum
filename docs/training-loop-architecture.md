# Training Loop Architecture (draft)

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

## Slice plan

1. Slice 1: spine schemas + one full mock path through the loop, offline, in CI.
2. Slice 2: real local path — TRL/unsloth fine-tune of a small open-weight model,
   inspect_ai gate, vllm serving, wired as a Practicum solver provider.
3. Slice 3: cloud variants (RunPod serving, remote sandboxes) as config-only diffs.
