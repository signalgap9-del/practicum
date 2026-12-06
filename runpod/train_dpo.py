"""Reference DPO trainer for Practicum loop correction pairs (optional stage).

Consumes the same ``dataset.json`` as train_sft.py but uses only
``kind=correction`` rows: ``chosen`` is the verifier-passed normalized final
patch, ``rejected`` is the first failed completion attempted against the same
original input.  That pairing is what makes the preference signal honest —
both sides were generated against the same starting state.

Typical slice-2 usage: run AFTER train_sft.py, starting from the SFT adapter,
with a low learning rate.  DPO from the raw base model also works; the
pipeline does not care because the eval gate is the only arbiter.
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


def load_correction_pairs(dataset_path: Path) -> list[dict]:
    document = json.loads(dataset_path.read_text(encoding="utf-8"))
    if document.get("schema_version") != "practicum.loop-dataset/v1alpha1":
        raise ValueError(f"{dataset_path} is not a practicum.loop-dataset/v1alpha1 document")
    rows: list[dict] = []
    for example in document.get("examples", []):
        if example.get("kind") != "correction":
            continue
        prompt = example.get("prompt")
        chosen = example.get("chosen")
        rejected = example.get("rejected")
        if not all(isinstance(v, str) and v.strip() for v in (prompt, chosen, rejected)):
            continue
        rows.append(
            {
                "prompt": [{"role": "user", "content": prompt}],
                "chosen": [{"role": "assistant", "content": chosen}],
                "rejected": [{"role": "assistant", "content": rejected}],
            }
        )
    if not rows:
        raise ValueError("dataset contains no correction pairs; run DPO only after real solver failures exist")
    return rows


def filtered_config(config_cls, values: dict, label: str) -> dict:
    valid = set(inspect.signature(config_cls.__init__).parameters)
    accepted = {key: value for key, value in values.items() if key in valid}
    unknown = sorted(key for key in values if key not in valid)
    if unknown:
        print(f"[train_dpo] WARNING: {label} keys not in installed version, ignored: {unknown}", file=sys.stderr)
    return accepted


def main() -> int:
    parser = argparse.ArgumentParser(description="Practicum loop DPO trainer (correction pairs)")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--base-model", required=True, help="base model or SFT checkpoint/adapter path")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--quantize-4bit", action="store_true")
    args = parser.parse_args()

    profile: dict = {}
    if args.config is not None:
        profile = json.loads(args.config.read_text(encoding="utf-8"))
    lora_profile = profile.get("training", {}).get("lora", {})

    rows = load_correction_pairs(args.dataset)
    print(f"[train_dpo] {len(rows)} correction pairs from {args.dataset}", file=sys.stderr)

    try:
        from datasets import Dataset
        from peft import LoraConfig
        from trl import DPOConfig, DPOTrainer
    except ImportError as exc:
        print(f"[train_dpo] missing dependency: {exc}; run setup.sh first", file=sys.stderr)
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

    dpo_values = {
        "output_dir": str(args.output_dir / "trainer"),
        "per_device_train_batch_size": 1,
        "gradient_accumulation_steps": 16,
        "learning_rate": 5e-5,
        "num_train_epochs": 1,
        "logging_steps": 5,
        "save_strategy": "no",
        "bf16": True,
        "beta": 0.1,
        "report_to": [],
        "max_length": int(profile.get("training", {}).get("seq_len", 8192)),
    }
    dpo_config = DPOConfig(**filtered_config(DPOConfig, dpo_values, "DPOConfig"))

    model_init: dict = {}
    if args.quantize_4bit:
        try:
            import torch
            from transformers import BitsAndBytesConfig

            model_init["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_compute_dtype=torch.bfloat16,
                bnb_4bit_use_double_quant=True,
            )
        except ImportError:
            print("[train_dpo] WARNING: bitsandbytes unavailable; ignoring --quantize-4bit", file=sys.stderr)

    trainer_kwargs: dict = {
        "model": args.base_model,
        "args": dpo_config,
        "train_dataset": dataset,
        "peft_config": peft_config,
    }
    valid_trainer = set(inspect.signature(DPOTrainer.__init__).parameters)
    trainer = DPOTrainer(**{k: v for k, v in trainer_kwargs.items() if k in valid_trainer})
    trainer.train()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    adapter_dir = args.output_dir / "adapter"
    trainer.save_model(str(adapter_dir))
    if trainer.processing_class is not None:
        trainer.processing_class.save_pretrained(str(adapter_dir))

    meta = {
        "schema_version": "practicum.runpod-training-meta/v1alpha1",
        "stage": "dpo",
        "base_model": args.base_model,
        "dataset_path": str(args.dataset),
        "dataset_sha256": _sha256_file(args.dataset),
        "pair_count": len(rows),
        "lora": lora_kwargs,
    }
    (args.output_dir / "training-meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(f"[train_dpo] adapter written to {adapter_dir}; merge or serve with --enable-lora per RUNBOOK.md", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
