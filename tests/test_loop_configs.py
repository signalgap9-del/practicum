"""Validation for slice-2 backend config profiles (offline, no GPU deps)."""

import json
from pathlib import Path

import pytest

CONFIG_DIR = Path(__file__).parent.parent / "examples" / "loop-configs"


def _load(name: str) -> dict:
    return json.loads((CONFIG_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(params=["qwen3-30b-a3b-moe-lora.json", "mistral-small-24b-dense-lora.json"])
def profile(request):
    return _load(request.param)


def test_profiles_have_required_skeleton(profile):
    assert profile["profile"] == "practicum.loop-config/v1alpha1"
    for key in ("name", "target", "training", "serving", "hardware", "contamination_guard"):
        assert key in profile, key


def test_lora_alpha_at_least_rank_and_router_frozen(profile):
    lora = profile["training"]["lora"]
    assert lora["alpha"] >= lora["rank"]
    assert lora["target_modules"]
    if profile.get("moe"):
        assert lora.get("freeze_router") is True, "MoE track must freeze the router"


def test_moe_section_present_iff_moe_model(profile):
    is_moe = "A3B" in profile["training"]["base_model"] or "moe" in profile["name"]
    assert (profile.get("moe") is not None) == is_moe
    if is_moe:
        moe = profile["moe"]
        assert moe["active_params_b"] < moe["total_params_b"]
        assert moe["active_experts"] < moe["num_experts"]
        assert "expert_load_balance_per_step" in moe["monitor"]


def test_serving_uses_ngram_spec_decoding_and_prefix_caching(profile):
    serving = profile["serving"]
    assert serving["engine"].startswith("vllm")
    spec = serving["speculative_decoding"]
    assert spec["method"] == "ngram"
    assert 1 <= spec["num_speculative_tokens"] <= 8
    assert serving["prefix_caching"] is True
    assert serving["chunked_prefill"] is True


def test_contamination_guard_declared_in_every_profile(profile):
    guard = profile["contamination_guard"].lower()
    assert "eval" in guard and ("digest" in guard or "task_id" in guard)


def test_both_tracks_paired_for_comparison():
    qwen = _load("qwen3-30b-a3b-moe-lora.json")
    mistral = _load("mistral-small-24b-dense-lora.json")
    assert qwen["training"]["lora"]["rank"] == mistral["training"]["lora"]["rank"]
    assert qwen["training"]["seq_len"] == mistral["training"]["seq_len"]
    assert qwen["training"]["epochs"] == mistral["training"]["epochs"]
