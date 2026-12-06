#!/usr/bin/env bash
# RunPod pod bootstrap. Tested against pytorch:2.x-cuda12.x templates.
# The pod template provides torch; this installs training/serving layers.
set -euo pipefail
pip install --no-cache-dir -r "$(dirname "$0")/requirements-runpod.txt"
pip install --no-cache-dir -e /workspace/practicum 2>/dev/null ||   pip install --no-cache-dir /workspace/practicum
python -c "import trl, vllm, peft; print('setup ok:', trl.__version__, vllm.__version__)"
