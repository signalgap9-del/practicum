# Component selection guide (what to take and why)

For researchers and production engineers wiring real backends into the loop.
Every recommendation here is load-bearing in `runpod/` or the backend
adapters; nothing is aspirational. Versions drift — treat this as a map of
decisions, not a pin file.

## The one-paragraph answer

Train with **TRL + PEFT** (LoRA), serve with **vLLM**, evaluate through
**Practicum's own runner** against an OpenAI-compatible endpoint, distribute
datasets/checkpoints with **HuggingFace Hub** (digest-pinned), and let the
loop evidence chain — not experiment trackers — be the provenance layer.

## Per-port decisions

### Training — TRL (`SFTTrainer`/`DPOTrainer`) + PEFT

- **Why**: the loop's dataset is already in TRL's native shapes. Positive rows
  are prompt-completion (`completion_only_loss=True` is the correct default —
  loss on the patch, not the prompt). Correction rows are DPO chosen/rejected
  pairs. Zero glue code beyond `runpod/train_sft.py`.
- **unsloth**: optional speed/memory win for single-GPU pods. It is an
  optimization, never a correctness dependency — the control plane must keep
  working with plain TRL. Their dynamic quants are also the right reference
  for understanding community local-inference claims (decode-only, MoE-only).
- **MoE-specific**: freeze the router; adapters on attention + expert FFN
  projections only. Monitor expert load balance/router entropy — collapse
  shows in routing before it shows in loss. DeepSeek-V3's aux-loss-free
  balancing (bias-term routing) is the reference for why you don't fix it
  with auxiliary losses.
- **Not chosen**: axolotl/torchtune/llama-factory — fine projects, but the
  loop needs programmatic control, not yaml-driven CLI frameworks. TRL's
  trainer classes are the thinnest correct layer.

### Serving — vLLM, one OpenAI-compatible adapter

- **Why**: the architecture's single serving port. Agent workloads are
  prefill-heavy and repetitive, so the leverage order is: prefix caching
  (same system+tool prompt every turn) → n-gram speculative decoding
  (`{"method":"ngram",...}` — diffs/tool calls repeat, high acceptance, zero
  draft-model cost) → chunked prefill → fp8.
- **sglang**: acceptable alternative behind the same port; RadixAttention is
  genuinely good for agent prefixes. Not the default because vLLM's MoE
  expert-parallel path is broader today.
- **llama.cpp / basalt / local quants**: decode-only optimizations. Agent
  loops die on prefill over RAM bandwidth. basalt specifically is
  Blackwell-only value — don't benchmark it on A100/H100.

### Evaluation — the harness itself, not an external leaderboard

- The eval backend (`loop/backends/eval_openai.py`) runs the golden suite
  through the real solver path and measures pass^k = fraction of tasks solved
  in ≥1 of k attempts. This is deliberately not inspect_ai/HELM/lm-eval:
  those measure static model outputs; the loop measures **task completion
  through the full agent pipeline**, which is the number that predicts
  production behavior.
- inspect_ai remains a reasonable complement for model-level analysis, but
  it cannot replace task-level verification — it doesn't apply patches or
  run verifiers.

### Data & artifacts — HuggingFace Hub with digest discipline

- Push datasets/checkpoints to the Hub for sharing, but the loop's own
  SHA-256 digests are the provenance of record. Hub revision hashes pin
  distribution; loop digests pin content. Never substitute "latest" for a
  digest — that is how contamination and irreproducibility sneak in.

### Experiment tracking — evidence chain, not wandb

- wandb/mlflow are optional visualization layers. The authoritative record
  is `loop-evidence.json`: every artifact hashed, every decision replayable
  offline. If a number can't be traced to a digest, it doesn't go in the
  README. This is the property researchers actually cite you for.

## What fills which production gap

| Gap in naive fine-tune scripts | Filled by |
|---|---|
| Train/eval contamination | `assert_train_eval_disjoint` hard-fail + digest provenance |
| "Improved!" with no baseline | strict regression gate, discard + serving shutdown |
| Oracle leakage into training prompts | solver-view reconstruction strips verifier expectations |
| Incremental repair diffs mislabeled as solutions | original-input→verified-final normalization |
| Unreplayable claims | content-addressed checkpoints + evidence chain |
| Serving cost blowup | prefix caching + ngram spec decoding defaults in profiles |
