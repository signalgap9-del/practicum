#!/usr/bin/env bash
# Serve a merged checkpoint with the slice-2 agent-workload optimizations.
# Usage: ./serve.sh <checkpoint-dir> [port]
set -euo pipefail
CKPT="${1:?usage: serve.sh <checkpoint-dir> [port]}"
PORT="${2:-8000}"
exec vllm serve "$CKPT"   --served-model-name practicum-candidate   --port "$PORT" --host 0.0.0.0   --max-model-len 32768   --gpu-memory-utilization 0.90   --enable-prefix-caching   --speculative-config '{"method":"ngram","num_speculative_tokens":5,"prompt_lookup_max":4,"prompt_lookup_min":1}'
# QLoRA (unmerged adapter) variant: serve the BASE model and attach the adapter:
#   vllm serve <base-model> --enable-lora --lora-modules practicum-candidate=<ckpt>/adapter ...
