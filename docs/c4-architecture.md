# C4 Architecture — Practicum

C4 views of the system: context, containers, and components. Code-level detail
lives in the linked module docs; this file is the map.

Related: [architecture.md](architecture.md) ·
[training-loop-architecture.md](training-loop-architecture.md) ·
[component-selection.md](component-selection.md)

---

## Level 1 — System Context

Practicum is a control plane that sits between three kinds of actors: the
engineer operating it, the agents/models attempting tasks, and the independent
tools that decide correctness. It never mutates production systems.

```mermaid
flowchart TB
    eng["AI engineer<br/>(operates loop, inspects evidence)"]
    agent["External coding agents<br/>Claude Code · Codex · custom CLI"]
    endpoint["OpenAI-compatible endpoints<br/>vLLM · SGLang · cloud APIs"]
    gpu["GPU training infrastructure<br/>RunPod pod · TRL/PEFT"]
    practicum["<b>Practicum</b><br/>control plane: tasks, isolation,<br/>oracles, evidence, post-training loop"]

    eng -->|runs CLI, reads evidence bundles| practicum
    practicum -->|solver-role tasks in isolated copies| agent
    practicum -->|chat completions / eval traffic| endpoint
    practicum -->|verified datasets, training configs| gpu
    gpu -->|checkpoints| endpoint
    endpoint -->|serves fine-tuned checkpoints| practicum
```

Key context-level rules:

- The **solver** (agent/model) never sees verifier expectations.
- The **verifier** never trusts solver rationale; it re-checks artifacts.
- **Evidence** is portable: replay needs no provider, network, or API key.

---

## Level 2 — Containers

```mermaid
flowchart TB
    subgraph host["Engineer's machine / CI"]
        cli["<b>CLI</b><br/>practicum run · replay · loop<br/>src/practicum/cli.py"]
        packs["<b>Domain packs</b><br/>tasks, fixtures, oracle wiring<br/>fixtures/"]
        runner["<b>Runner core</b><br/>bounded solver/verifier loop,<br/>transactional patch apply<br/>src/practicum/"]
        adapters["<b>Agent adapters</b><br/>mock · openai-compatible ·<br/>claude-code · codex · external<br/>src/practicum/providers/"]
        oracles["<b>Verifier layer</b><br/>independent domain oracles<br/>src/practicum/verifiers/"]
        store[("<b>Evidence store</b><br/>hashed, replayable bundles<br/>.practicum/")]
        spine["<b>Loop spine</b><br/>failure taxonomy → datasets →<br/>promotion gates<br/>src/practicum/loop/"]
        backends["<b>Backend adapters</b><br/>eval_openai · vllm_serving ·<br/>subprocess_training<br/>src/practicum/loop/backends/"]
    end

    cli --> runner
    packs --> runner
    runner --> adapters
    runner --> oracles
    runner --> store
    store --> spine
    spine --> backends
    backends -.->|OpenAI-compatible| endpoint2["vLLM/SGLang endpoint"]
    backends -.->|subprocess trainers| trl["TRL/PEFT training<br/>(runpod bundle)"]
```

| Container | Responsibility | Constraint |
|---|---|---|
| CLI | Single `cli-result/v1alpha1` JSON contract; nonzero exit unless solved | No human text around JSON output |
| Domain packs | Machine-readable tasks + hidden verifier expectations | Solver-role view must omit expectations |
| Runner core | Copy input → isolated workspace → bounded propose/verify loop | Patches apply only inside the copy |
| Agent adapters | One `SolverProvider` contract per external agent/endpoint | Providers return unified diffs only |
| Verifier layer | Independent correctness decision per domain | Never self-graded by the solver |
| Evidence store | Inputs, patches, verdicts, hashes, replay instructions | Input files hashed before/after |
| Loop spine | Turn evidence into training signal and promotion decisions | Schemas first; backends plug into spine |
| Backend adapters | Narrow `Protocol` ports to real infra | Lazy imports; core stays dependency-free |

---

## Level 3 — Component view: post-training loop spine

The spine is the product: the data contract between stages. Each component is a
small module with one job; arrows are schema-versioned artifacts.

```mermaid
flowchart LR
    ev["evidence bundles<br/>(runner output)"]
    cls["<b>failure classifier</b><br/>taxonomy schema<br/>loop/spine.py"]
    ds["<b>dataset builder</b><br/>SFT positives + correction pairs<br/>provenance-hashed<br/>loop/spine.py"]
    trn["<b>TrainingBackend port</b><br/>mock default · TRL real<br/>loop/ports.py"]
    gate["<b>promotion gate</b><br/>strict pass^k on golden suite<br/>loop/pipeline.py"]
    srv["<b>ServingBackend port</b><br/>OpenAI-compatible endpoint<br/>loop/backends/vllm_serving.py"]
    sol["<b>solver wiring</b><br/>new endpoint as provider<br/>providers/"]

    ev --> cls --> ds --> trn --> gate
    gate -->|pass| srv --> sol
    gate -->|fail| ds
    sol -.->|next run produces new evidence| ev
```

Component contracts:

- **failure classifier** — every failure gets a machine-readable taxonomy label;
  unlabeled failures cannot silently enter a dataset.
- **dataset builder** — positive examples come only from verifier-passed runs;
  correction pairs come from (failed artifact → verifier-passed repair) within
  the same task. Every example carries provenance hashes back to its evidence
  bundle.
- **TrainingBackend** — dataset in, checkpoint reference out. The default mock
  is a wiring test; the real implementation shells out to TRL trainers
  (`runpod/train_sft.py`, `runpod/train_dpo.py`) so training mechanics stay in
  the ecosystem, not in this repo.
- **promotion gate** — a checkpoint is promoted only if strict pass^k on the
  golden suite meets the configured threshold. A failed gate routes the run
  back into dataset analysis rather than shipping.
- **ServingBackend** — exactly one adapter shape: OpenAI-compatible endpoint.
  vLLM, SGLang, RunPod, Together are config variants, never code branches.

---

## Why these boundaries exist (and what they cost)

1. **Oracle independence is the whole point.** The moment a solver can grade
   itself, every downstream artifact — evidence, datasets, promotion gates —
   becomes noise. This is the same argument neuro-symbolic literature makes for
   industrial agents: generation is probabilistic, so validity must be decided
   by a symbolic checker that does not share the generator's failure modes.
2. **Evidence before intelligence claims.** Every artifact is hashed and
   replayable because an unreplayable pass count is marketing, not measurement.
3. **Mock-default backends are a feature.** CI runs the full spine offline;
   real GPUs enter only through narrow ports. The cost is indirection; the
   payoff is that no test ever lies about being a benchmark.
4. **One serving adapter.** Every major serving engine converged on
   OpenAI-compatible APIs. Supporting exactly that shape keeps provider
   differences in config files where they belong.
