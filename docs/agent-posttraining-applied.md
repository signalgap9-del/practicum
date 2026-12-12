# Agent Post-Training, Applied

How agents actually learn: trajectories, verification-filtered SFT, preference
pairs, RLVR, and distillation — written from the applied-AI side, and mapped to
how Practicum implements each stage.

This document explains *why the pipeline is shaped the way it is*. Mechanics:
[training-loop-architecture.md](training-loop-architecture.md) ·
[component-selection.md](component-selection.md) ·
[moe-posttraining-plan.md](moe-posttraining-plan.md)

---

## 1. Agents don't learn from text — they learn from trajectories

A base model learns from documents. An agent acts in episodes, and the unit of
learning is the **trajectory**:

```text
τ = (observation₀, action₀, result₀, observation₁, action₁, result₁, …, outcome)
```

Concretely, for a coding or engineering agent one trajectory is: the task
context the model saw, each tool call it emitted (file edit, shell command,
CAD operation), each tool result that came back, and the final artifact. The
outcome is decided **outside** the model — by a test suite, a compiler, or in
Practicum's case an independent domain oracle.

Everything in agent post-training is downstream of one observation:

> You can only train on outcomes you can check. The oracle bottleneck is the
> dataset bottleneck.

This is why coding agents improved first (compilers and tests are free
oracles), and why physical/engineering domains lag: no oracle, no verified
trajectories, no training signal. Building the checker *is* building the data
engine. (In the literature this is the neuro-symbolic split — neural
generation, symbolic validation. Recent industrial-configurator work
(arXiv:2609.29947) taxonomizes the integration as hybrid inference — symbolic
constraints checking each generation step — vs. hybrid fine-tuning and hybrid
training, where the checker shapes the weights themselves. Practicum is built
to do all three from the same evidence stream.)

## 2. Stage one: SFT on verified trajectories (behavior cloning with a filter)

The naive version of trajectory SFT: collect agent runs, format them as
multi-turn conversations, train. **This actively hurts the model** if you skip
one step, because failed trajectories teach failure habits — rambling tool
use, giving up early, ignoring error output.

The filter that matters: train only on trajectories the **independent oracle
passed**. This is rejection-sampling fine-tuning (the STaR/RAFT family of
ideas): generate many attempts, keep the verified successes, discard the rest.
The verifier pass rate is what makes the dataset gold rather than noise.

Practical details that separate working pipelines from demos:

- **Provenance**: every training example hashes back to the evidence bundle it
  came from. If you can't replay where an example came from, you can't debug
  what the model learned.
- **Truncation discipline**: trajectories are long; naive truncation drops the
  outcome. Keep the failure/repair tail intact — the interesting decisions are
  usually late in the episode.
- **Dedup and contamination**: golden eval tasks must never appear in training
  data, even reworded. Content-addressed dedup on normalized task embeddings is
  the minimum bar.
- **Loss masking**: train on the agent's actions (assistant turns, tool calls),
  not on tool outputs. Supervising observation tokens teaches the model to
  hallucinate tool results — the exact failure mode you are trying to remove.

In Practicum this stage is `loop/spine.py` (verification-filtered dataset
construction, provenance hashing) feeding a standard **TRL `SFTTrainer`**
(`runpod/train_sft.py`). We deliberately do not implement training loops by
hand — see §6.

## 3. Stage two: correction pairs and preference learning (DPO)

SFT clones successes. But the highest-signal data in an agent system is the
**(failure, repair) pair**: same task, same context, one trajectory that the
oracle rejected and one that it passed. That is a preference pair, and it is
almost free — the harness produces it naturally whenever an agent iterates to
a fix.

DPO (direct preference optimization) trains on these pairs without a separate
reward model: increase the relative likelihood of the repaired trajectory,
decrease the failed one. Applied notes:

- Pair quality dominates quantity. Pairs must share the task context — a
  success from an easier task is not a valid "chosen" example.
- The rejected side must be a *plausible* failure. Training against
  garbage-tier failures teaches nothing; training against near-miss failures
  (wrong constraint satisfied the wrong way, patch that passes format but not
  semantics) teaches discrimination.
- This is where counterexample-guided repair loops (e.g. arXiv:2612.02965,
  which uses solver counterexamples to iteratively refine LLM outputs) connect
  to training: the verifier's structured diagnostics are exactly the
  information a correction pair should encode.

Practicum: correction-pair construction in the spine; **TRL `DPOTrainer`** in
`runpod/train_dpo.py`.

## 4. Stage three: RLVR — when the oracle becomes a reward

Once you have a machine-checkable verdict, you can skip offline datasets
entirely and train with **RL with verifiable rewards** (RLVR): sample
trajectories, score them with the oracle, update with a policy-gradient method
(GRPO/PPO-family). This is the recipe behind the reasoning-model wave, and it
transfers to agents wherever a cheap, deterministic checker exists.

RLVR is powerful and genuinely dangerous in equal measure. The failure modes
are all reward-specification failures:

- **Reward hacking**: the model finds the cheapest artifact that satisfies the
  checker instead of the intended behavior. The defense is verifier quality —
  which means verifier engineering *is* reward engineering. A shallow oracle
  produces a deep hacker.
- **Verifier overfitting**: pass rates climb on tasks whose checkers are weak
  while real capability stalls. Defense: held-out verifier suites the training
  loop never sees, and human spot-audits of passes.
- **pass^k collapse**: single-sample success looks fine while consistency
  craters. Strict pass^k (all k samples must pass) is the honest gate for
  reliability claims, and it is what Practicum's promotion gate implements —
  a checkpoint that passes once in five tries is not a better checkpoint.

Because reward quality is oracle quality, RLVR is never stage one. You need
the evidence pipeline, taxonomy, and eval discipline first — which is why this
document is ordered the way it is.

## 5. Stage four: distillation — why on-premise forces it

Manufacturing and engineering customers increasingly mandate air-gapped
deployment: data does not leave the site. That caps you at whatever model fits
the customer's GPUs — often a small MoE or dense model a fraction the size of
the frontier teacher.

Distillation is the bridge: the big teacher (API model or large open-weight
model) generates and repairs trajectories; the oracle verifies them; the small
student trains on the *verified* output. Two points practitioners miss:

- Distillation does not compress capability, it compresses *behavior on a
  distribution*. The domain pack defines that distribution. This is why
  domain-specialized agents are the natural shape of on-prem AI — you are not
  shrinking a generalist, you are extracting a specialist.
- The teacher's failures are also useful — as DPO rejected samples, once the
  oracle labels them. Nothing verified goes to waste.

Serving the result (vLLM `--enable-lora` for adapter-hot-swapping, AWQ/FP8
quantization) is a deployment concern, but it feeds back into training:
QLoRA-merged checkpoints behave differently from base+adapter serving, which
is why `train_sft.py` exposes `--quantize-4bit` and `--no-merge` explicitly.

## 6. The stack decision: use the ecosystem, don't reimplement it

Every stage above is a solved engineering problem with maintained open-source
implementations. Hand-rolling them is how applied teams lose months:

| Stage | Use | Don't |
|---|---|---|
| SFT / DPO training | **TRL** (`SFTTrainer`, `DPOTrainer`) | custom training loops |
| Adapters | **PEFT** (LoRA, QLoRA via bitsandbytes 4-bit) | hand-rolled low-rank layers |
| Serving | **vLLM / SGLang** (OpenAI-compatible) | bespoke inference servers |
| Datasets | **Hugging Face `datasets`** + content hashing | ad-hoc JSONL folders |
| GPU infra | pinned runbook + container (`runpod/`) | snowflake manual setups |

The reasoning is not laziness, it is where the risk lives. The moat in applied
agent systems is **data quality, oracle quality, and evaluation discipline** —
none of which the frameworks give you, and all of which you pay for if you
spend your time reimplementing what TRL already tests. Practicum's bet: the
control plane (evidence, verification, gates) is the part worth owning;
training mechanics are the part worth outsourcing to the ecosystem. See
[component-selection.md](component-selection.md) for the per-component
rationale.

## 7. The loop, honestly stated

```text
verified trajectories → SFT (behavior cloning, loss-masked, provenance-hashed)
(failure, repair) pairs → DPO preference shaping
oracle as reward      → RLVR, guarded by held-out verifiers + strict pass^k
big teacher → small student → distillation for air-gapped serving
        ↑                                                   |
        └──────── new evidence from the improved agent ─────┘
```

Each arrow is a schema-versioned, replayable artifact. What this pipeline
claims is measurable improvement on a defined domain distribution. What it
does not claim is general intelligence — and in applied work, that honesty is
what makes the numbers worth anything.

## References and further reading

- arXiv:2609.29947 — Neuro-symbolic AI for industrial configuration; the
  hybrid inference / fine-tuning / training taxonomy this pipeline instantiates
- arXiv:2612.02965 — Counterexample-guided neuro-symbolic verification and
  refinement; the structure of repair loops that generate DPO pairs
- IOF Core Ontology & ISA-95 object models — the vocabulary layer when the
  domain is manufacturing (equipment, material/lot, process, recipe entities)
- TRL / PEFT / vLLM documentation — the training and serving mechanics this
  repo deliberately does not reimplement
