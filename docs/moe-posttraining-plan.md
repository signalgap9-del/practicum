# MoE/Dense Post-Training Plan (slice 2 preparation)

Status: plan + validated config profiles. No GPU code yet — this document is the
checklist slice 2 executes against. Everything here honors the offline-first
invariant: profiles are data, not dependencies.

## Decision: what are we building?

An **infra-config patch-generation specialist**, trained by Practicum's own loop.
The loop from slice 1 already produces verification-filtered positive rows and
correction pairs from real solver failures. Slice 2 points that dataset at two
parallel tracks and lets the eval gate arbitrate:

| | Track A (dense baseline) | Track B (MoE) |
|---|---|---|
| Base | `Mistral-Small-3.2-24B-Instruct` | `Qwen3-30B-A3B-Instruct` |
| Why | European ecosystem relevance; dense = zero routing failure modes; controlled baseline | Active params 3.3B -> cheap serving; the MoE expertise employers test for |
| Train | 1xA100-80G qlora | 2xA100-80G lora (1x qlora fallback) |
| Serve/eval | 1xL40S fp8 | 1xL40S fp8 / 1xA100 bf16 |

Both tracks train on **identical dataset digests** for a fair comparison. The
comparison itself is the publishable artifact: "same verification-filtered data,
dense vs MoE, measured by replayable pass^k" — that is a researcher-grade result,
not a marketing claim.

## MoE fine-tuning: what actually matters (and what employers probe)

1. **Never train the router in slice 2.** LoRA adapters go on attention + expert
   FFN projections only. Routing drift after naive fine-tuning collapses expert
   utilization — a small number of experts end up doing all the work and the MoE
   advantage evaporates. Both profiles encode `freeze_router`/equivalent.
2. **Load balancing**: DeepSeek-V3's aux-loss-free balancing (a learned bias term
   on routing logits) exists *because* auxiliary balance losses degrade quality.
   Do not cargo-cult aux losses. Monitor instead: per-step expert load histogram,
   router entropy. Collapse shows up in monitoring before it shows up in loss.
3. **Full fine-tune of 500B-class MoE is not a real workload.** Nobody does it
   outside frontier labs; the real interview/production skill is adapter-based
   specialization + serving cost engineering. Sparse expert activation is exactly
   why a 30B-A3B serves like a ~3B model at decode time.
4. **MoE serving extras** (vLLM): expert parallelism across GPUs, expert-aware
   batching. Memory-bound decode benefits because only active experts are read —
   the same reason community "35B on 4GB VRAM" claims are MoE-only phenomena.

## Serving optimization: the agent-workload priority order

Agent loops are prefill-heavy and repetitive. Ordered by leverage for our solver:

1. **Prefix caching** — the loop resends near-identical system/tool specs every
   turn. Biggest single win, zero quality cost.
2. **n-gram speculative decoding** — patch diffs and tool calls are highly
   repetitive, so statistical n-gram drafts get high acceptance at zero
   draft-model cost. Both profiles set `prompt_lookup` configs.
3. **Chunked prefill** — keeps decode latency stable while long evidence-laden
   prompts ingest.
4. **fp8 quant serving** on L40S/A100 for the eval gate pod.
5. (Not for us yet) eagle/medusa-style draft models — quality tuning cost not
   justified at slice-2 scale.

## Local-inference reality check (for reference, not for our serving path)

- Community claims (4–16GB VRAM, 70 tok/s) are **decode-only, MoE-only, heavily
  quantized** (unsloth dynamic quants, IQ3-class) numbers with RAM offload.
  Agent loops die on prefill over RAM bandwidth. Useful for a dev's chat client,
  not for the solver backend.
- `jesdga95/basalt` (Blackwell-optimized inference engine, C++, high commit
  velocity) is worth benchmarking **only on Blackwell** (RTX 5090/B200-class).
  On A100/H100 its differentiation mostly disappears; do not waste RunPod money
  testing it there.
- Mistral side for local European relevance: Mistral Small 24B dense at Q4 fits
  16GB VRAM for chat; same prefill caveat.

## Slice 2 execution checklist

- [ ] RunPod template: pytorch 2.x + cuda 12.8 image; install trl/peft/vllm pinned
- [ ] `TrainingBackend` real impl: launches trl job, emits `CheckpointRef` with
      real artifact digests (adapter weights), dataset digest threaded through
- [ ] `ServingBackend` real impl: boots vllm openai-compatible server with the
      profile's speculative/prefix-caching flags, health-checks `/v1/models`
- [ ] `EvalBackend` real impl: runs golden suite against the endpoint through the
      existing solver provider path (OpenAI-compatible), pass^k from real runs
- [ ] MoE monitor hook: log router entropy + expert load per N steps; abort+flag
      on collapse threshold (this is evidence too — write it into loop evidence)
- [ ] Round 0 baseline: base models untuned through the gate for both tracks
- [ ] Round 1: train on round-0 failures only (digest-disjoint from eval),
      compare dense vs MoE delta. Publish numbers only with replay evidence
- [ ] Cost ledger: pod-hours per round recorded in loop evidence — cost per
      pass^k point is the metric production people actually scan for

## Hard rules carried from slice 1

- Eval task_ids never in training data — the pipeline already hard-fails; do not
  bypass it "just for a quick experiment", that is how contamination scandals start
- Mock-eval fixture numbers are never quotable as model performance
- Any claim in a future README update must link replayable loop evidence
