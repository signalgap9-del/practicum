"""Reference SFT trainer for Practicum loop datasets (RunPod / GPU hosts).

Consumes the loop's ``dataset.json`` and fine-tunes an instruct model with
LoRA via TRL's ``SFTTrainer``.  Heavy dependencies (torch/transformers/trl)
live HERE, in the pod environment — never in the practicum core package.

Design decisions a researcher should know before editing:

- Rows become **conversational prompt-completion** examples so the base
  model's own chat template is applied.  Loss is computed on the completion
  only (TRL default for prompt-completion datasets), which matches the
  control-plane semantics: the prompt is solver input, the completion is the
  verified patch.
- ``kind=positive`` rows and the ``chosen`` side of ``kind=correction`` rows
  are all verifier-passed completions, so all of them are SFT material.  The
  ``rejected`` side is DPO material (see train_dpo.py), never SFT.
- Trainer config keys are filtered against the installed TRL version's
  ``SFTConfig`` signature at runtime — unknown keys warn instead of crashing,
  so this script survives TRL upgrades.
- The merged model is written at the output root so ``vllm serve <out-dir>``
  works directly; the raw adapter is kept under ``adapter/`` for inspection.
  With 4-bit quantization (QLoRA fallback) merging is unreliable — pass
  ``--no-merge`` and serve base+adapter with vllm ``--enable-lora`` instead
  (see RUNBOOK.md).
- ``training-meta.json`` records the dataset digest and every hyperparameter
  so the checkpoint directory itself carries provenance.

Usage:
    python train_sft.py --dataset dataset.json --base-model Qwen/Qwen3-30B-A3B-Instruct \
        --output-dir /workspace/ckpt --config qwen3-30b-a3b-moe-lora.json
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import sys
from pathlib import Path


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_loop_examples(dataset_path: Path) -> list[dict]:
    """Extract verifier-passed prompt/completion pairs from a loop dataset."""

    document = json.loads(dataset_path.read_text(encoding="utf-8"))
    if document.get("schema_version") != "practicum.loop-dataset/v1alpha1":
        raise ValueError(f"{dataset_path} is not a practicum.loop-dataset/v1alpha1 document")
    rows: list[dict] = []
    for example in document.get("examples", []):
        prompt = example.get("prompt")
        chosen = example.get("chosen")
        if not isinstance(prompt, str) or not isinstance(chosen, str) or not chosen.strip():
            continue
        rows.append(
            {
                "prompt": [{"role": "user", "content": prompt}],
                "completion": [{"role": "assistant", "content": chosen}],
                "example_id": example.get("example_id"),
                "kind": example.get("kind"),
            }
        )
    if not rows:
        raise ValueError("dataset contains no usable verifier-passed rows")
    return rows


def filtered_config(config_cls, values: dict, label: str) -> dict:
    valid = set(inspect.signature(config_cls.__init__).parameters)
    accepted = {key: value for key, value in values.items() if key in valid}
    unknown = sorted(key for key in values if key not in valid)
    if unknown:
        print(f"[train_sft] WARNING: {label} keys not in installed version, ignored: {unknown}", file=sys.stderr)
    return accepted


def main() -> int:
    parser = argparse.ArgumentParser(description="Practicum loop SFT trainer (LoRA/QLoRA)")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--base-model", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=None, help="loop-config profile JSON (examples/loop-configs)")
    parser.add_argument("--quantize-4bit", action="store_true", help="QLoRA fallback for single-GPU pods")
    parser.add_argument("--no-merge", action="store_true", help="skip merge; serve with vllm --enable-lora instead")
    args = parser.parse_args()

    profile: dict = {}
    if args.config is not None:
        profile = json.loads(args.config.read_text(encoding="utf-8"))
    training_profile = profile.get("training", {})
    lora_profile = training_profile.get("lora", {})

    rows = load_loop_examples(args.dataset)
    print(f"[train_sft] {len(rows)} verifier-passed rows from {args.dataset}", file=sys.stderr)

    try:
        from datasets import Dataset
        from peft import LoraConfig
        from trl import SFTConfig, SFTTrainer
    except ImportError as exc:
        print(f"[train_sft] missing dependency: {exc}; run setup.sh first", file=sys.stderr)
        return 2

    dataset = Dataset.from_list(rows)

    lora_kwargs = {
        "r": int(lora_profile.get("rank", 32)),
        "lora_alpha": int(lora_profile.get("alpha", 64)),
        "lora_dropout": float(lora_profile.get("dropout", 0.0)),
        "bias": "none",
        "task_type": "CAUSAL_LM",
        "target_modules": list(
            lora_profile.get(
                "target_modules",
                ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
            )
        ),
    }
    peft_config = LoraConfig(**filtered_config(LoraConfig, lora_kwargs, "LoraConfig"))

    model_kwargs: dict = {}
    if args.quantize_4bit:
        try:
            import torch
            from transformers import BitsAndBytesConfig

            model_kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.bfloat16,
                bnb_4bit_use_double_quant=True,
            )
        except ImportError:
            print("[train_sft] WARNING: bitsandbytes unavailable; ignoring --quantize-4bit", file=sys.stderr)

    seq_len = int(training_profile.get("seq_len", 8192))
    sft_values = {
        "output_dir": str(args.output_dir / "trainer"),
        "per_device_train_batch_size": 1,
        "gradient_accumulation_steps": int(training_profile.get("batch_effective", 32)),
        "learning_rate": float(training_profile.get("lr", 1e-4)),
        "num_train_epochs": float(training_profile.get("epochs", 2)),
        "logging_steps": 5,
        "save_strategy": "no",
        "bf16": True,
        "completion_only_loss": True,
        "packing": False,
        "report_to": [],
        "max_length": seq_len,
        "max_seq_length": seq_len,  # older TRL name; filtered out when unsupported
        "dataset_num_proc": 1,
        "model_init_kwargs": model_kwargs or None,
    }
    sft_values = {key: value for key, value in sft_values.items() if value is not None}
    sft_config = SFTConfig(**filtered_config(SFTConfig, sft_values, "SFTConfig"))

    trainer = SFTTrainer(
        model=args.base_model,
        args=sft_config,
        train_dataset=dataset,
        peft_config=peft_config,
    )
    trainer.train()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    adapter_dir = args.output_dir / "adapter"
    trainer.save_model(str(adapter_dir))
    if trainer.processing_class is not None:
        trainer.processing_class.save_pretrained(str(adapter_dir))

    merged = False
    if not args.no_merge and not args.quantize_4bit:
        print("[train_sft] merging adapter into base weights at output root", file=sys.stderr)
        merged_model = trainer.model.merge_and_unload()
        merged_model.save_pretrained(str(args.output_dir))
        if trainer.processing_class is not None:
            trainer.processing_class.save_pretrained(str(args.output_dir))
        merged = True
    elif not args.no_merge:
        print(
            "[train_sft] 4-bit base cannot be merged reliably; adapter kept under adapter/. "
            "Serve with vllm --enable-lora --lora-modules (see RUNBOOK.md).",
            file=sys.stderr,
        )

    meta = {
        "schema_version": "practicum.runpod-training-meta/v1alpha1",
        "base_model": args.base_model,
        "dataset_path": str(args.dataset),
        "dataset_sha256": _sha256_file(args.dataset),
        "row_count": len(rows),
        "lora": lora_kwargs,
        "quantized_4bit": bool(args.quantize_4bit),
        "merged_at_output_root": merged,
        "sft_config_effective": {key: str(value) for key, value in filtered_config(SFTConfig, sft_values, "SFTConfig").items()},
    }
    (args.output_dir / "training-meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"[train_sft] checkpoint written to {args.output_dir} (merged={merged})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
