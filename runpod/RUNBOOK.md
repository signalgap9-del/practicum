# RunPod slice-2 runbook

This is the executable path from zero to a real training-loop round on rented
GPU. Every step is copy-pasteable; nothing requires local hardware.

## 0. Pod selection

| Purpose | Minimum | Comfortable | ~Cost/hr (community cloud, verify before renting) |
|---|---|---|---|
| Train Qwen3-30B-A3B LoRA (bf16) | 2xA100-80G | 2xH100 | $4-6 |
| Train Qwen3-30B-A3B QLoRA fallback | 1xA100-80G | 1xH100-80G | $2-3 |
| Train Mistral-Small-24B QLoRA | 1xA100-80G | — | $2-3 |
| Serve + eval either candidate | 1xL40S-48G | 1xA100-80G | $1-2 |

Template: `runpod/pytorch:2.x-cuda12.x` (any recent 2.x/cu121+ template).
One pod can do everything sequentially if you accept stopping training before
serving; two pods let eval overlap the next round. Do **not** test
`jesdga95/basalt` here — it only differentiates on Blackwell hardware.

## 1. Bootstrap

```bash
git clone <your-fork-or-upstream> /workspace/practicum
cd /workspace/practicum
bash runpod/setup.sh
```

## 2. Produce round-0 evidence (cheap, CPU-only)

Generate solver failures with the UNMODIFIED base model so the first dataset
is honest. Serve the base model first:

```bash
vllm serve Qwen/Qwen3-30B-A3B-Instruct --port 8000 --host 0.0.0.0 \
  --gpu-memory-utilization 0.9 --max-model-len 32768 &
# wait for /v1/models to report ready, then:
practicum run --suite fixtures/infra-config --out .practicum/round0 \
  --provider openai-compatible --openai-base-url http://127.0.0.1:8000/v1 \
  --openai-model Qwen/Qwen3-30B-A3B-Instruct --openai-timeout 120
```

Record round-0 baseline pass^k: count solved/total in the suite summary.
This number is the `--baseline-pass-at-k` for round 1. Kill the server after.

IMPORTANT CONTAMINATION RULE: split the golden eval suite BEFORE generating
training evidence — mechanized, not manual:

```bash
python runpod/split_golden.py --suite fixtures/infra-config   --golden-out /workspace/golden-suite --golden-count 2
```

Everything not copied is fair game for training evidence; the manifest pins
which side each task is on. Never let the same
task_id appear in both. The pipeline hard-fails on overlap, but split first
so you have eval tasks left at all.

## 3. Run the whole loop in one command

```bash
practicum loop \
  --evidence .practicum/round0/bundles/<task-run>/evidence.json \
  --golden-suite /workspace/golden-suite \
  --out .practicum/loop-round1 \
  --base-model Qwen/Qwen3-30B-A3B-Instruct \
  --baseline-pass-at-k <round0-number> \
  --backend-config runpod/loop-backend-config.json
```

That one call: builds the verification-filtered dataset → trains LoRA via
`runpod/train_sft.py` → digests the checkpoint → spawns vllm with n-gram
speculative decoding + prefix caching → measures real pass^k on the golden
suite through the actual solver path → promotes or discards with replayable
evidence. If the gate discards, the endpoint is shut down automatically.

## 4. Manual control (when iterating)

```bash
python runpod/train_sft.py --dataset .practicum/loop-round1/dataset.json \
  --base-model Qwen/Qwen3-30B-A3B-Instruct --output-dir /workspace/ckpt-r1 \
  --config examples/loop-configs/qwen3-30b-a3b-moe-lora.json
bash runpod/serve.sh /workspace/ckpt-r1 8000
```

QLoRA fallback (1xA100): add `--quantize-4bit` — but then merging is skipped
and you must serve with `--enable-lora --lora-modules` per the comment in
`serve.sh`. This is a known limitation of 4-bit merging, not a bug.

## 5. Optional DPO stage

After round 1 produces fresh failures, round 2's dataset will contain
correction pairs. DPO on top of the SFT adapter:

```bash
python runpod/train_dpo.py --dataset .practicum/loop-round2/dataset.json \
  --base-model /workspace/ckpt-r1 --output-dir /workspace/ckpt-r2-dpo
```

## 6. MoE monitoring (Qwen track)

During training watch for expert collapse: if the model's generations
degenerate into repetition early, check router health. The profile
(`examples/loop-configs/qwen3-30b-a3b-moe-lora.json`) lists what to monitor.
The router is frozen by the LoRA config (adapters on attention/expert FFN
projections only) — do not unfreeze it in slice 2.

## 7b. Publishing to HuggingFace Hub (optional sharing step)

The loop digests are the provenance of record; the Hub is distribution only:

```bash
huggingface-cli upload <your-org>/practicum-qwen-moe-r1 /workspace/ckpt-r1   --commit-message "round 1; dataset digest in training-meta.json"
huggingface-cli upload <your-org>/practicum-loop-datasets .practicum/loop-round1/dataset.json
```

Always cite the loop-evidence digest chain next to any Hub link — a Hub
revision without the evidence chain is an unverifiable artifact.

## 7. What to report

Only numbers with replay evidence: the loop-evidence.json digest chain plus
cost. Cost per pass^k point = (pod-hours × price) / delta. Anything else is
marketing.
