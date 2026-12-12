# Scientific and Industrial AI Research Landscape for Domain Packs

*Research synthesis for Practicum domain-pack direction. Primary sources are linked inline. This document is a map of evidence, not a claim that Practicum currently implements these domains.*

## 1. Why this map exists

The first implemented Practicum slice is infrastructure configuration repair because it has cheap offline oracles. The longer-term opportunity is broader: domains where an experiment, simulation, solver, instrument, or workflow can independently check what an agent did.

Semiconductor manufacturing, aerospace manufacturing, materials science, and biomanufacturing share the same structural constraints:

- experiments are expensive;
- data is limited and often proprietary;
- the action space is constrained by physics, equipment, protocol, or certification;
- a plausible answer is not evidence;
- incorrect actions can scrap material, damage equipment, or invalidate a batch;
- deployment requires traceability and verification.

The useful research pattern is therefore not generic anomaly detection. It is **decision-making under expensive experiments and verifiable constraints**.

## 2. Semiconductor equipment and process AI

### 2.1 Computational lithography and inverse problems

The mathematically deepest AI work in semiconductor equipment is inverse design and computational imaging, not telemetry classification.

Evidence:

- [ILILT: Implicit Learning of Inverse Lithography Technologies](https://arxiv.org/pdf/2405.03574) formulates inverse lithography as a constrained non-convex optimization problem and asks whether learned models can generate high-quality masks directly rather than merely initialize numerical inverse-lithography solvers.
- ASML describes Brion Newron as a deep-learning-based OPC solution meeting production quality requirements in its [Larry Luo Fellow profile](https://www.asml.com/en/technology/how-we-innovate/fellows/larry-luo).
- [Full-chip application of machine learning SRAFs](https://doi.org/10.1117/12.2524051) trains a deep convolutional network on inverse-mask-optimization outputs and reports a 24% depth-of-focus improvement on a DRAM contact-hole layer, validated on wafer.
- [EUV reflection ptychography based on automatic differentiation](https://arxiv.org/abs/2311.14780) treats metrology reconstruction as a large-scale inverse problem, optimizing more than 200 million parameters with automatic differentiation.

Implication: the important object is not a sensor anomaly score. It is the loop connecting a physical forward model, an inverse problem, a numerical optimizer, a neural surrogate, and production compute constraints.

### 2.2 Metrology and inspection as production ML systems

Evidence:

- [ASML smart overlay metrology](https://doi.org/10.1117/12.2297513) combines physics-based model outputs with deep learning inputs to infer dense overlay signatures from sparse measurements.
- KLA's [AI measurement in imaging-based overlay metrology](https://doi.org/10.1117/12.3010281) uses pretrained image features and deep learning for high-speed focusing and centering of overlay targets.
- KLA's [modeled-TIS overlay reduction](https://doi.org/10.1117/12.2550747) predicts tool-induced-shift corrections rather than measuring every wafer directly.
- KLA's [machine-learning robustness in overlay metrology](https://doi.org/10.1117/12.2657438) is particularly relevant: process variation and tool-state changes degrade the model in production, so the authors add automatic distribution-shift detection and retraining triggers.

Implication: production ML in equipment is a lifecycle problem. The system must know when its measurement distribution moved, when retraining is justified, and what evidence supports continued use.

### 2.3 Process recipe optimization and expensive experiments

Evidence:

- Applied Materials' [AppliedPRO process recipe optimizer](https://doi.org/10.1117/12.2661320) models 10 process-recipe knobs and 8 wafer metrics for a Samsung BEOL spacer-etch use case. The reported optimized condition reduced spacer-tail by 73% on coupons and was validated on full wafers.
- Lam Research's [human–machine collaboration for semiconductor process development](https://newsroom.lamresearch.com/content/dam/newsroom/download/Nature_PDF_Human-Machine_Collaboration_3.8.23.pdf) builds a controlled virtual process game for plasma etch development. Human experts perform better early; algorithms are more cost-efficient near tight tolerances; a human-first/computer-last strategy halves cost-to-target in the reported comparison.
- [Gaussian-process optimization for sputtering deposition](https://doi.org/10.1109/tsm.2021.3132562) uses limited experimental data and physics-informed priors to optimize process and equipment parameters.
- The systematic review [Exploring Machine Learning for Semiconductor Process Optimization](https://doi.org/10.1109/tai.2024.3429479) identifies advanced process control, virtual metrology, and quality control as recurring application areas.

Implication: the research object is sequential decision-making under expensive experiments. Bayesian optimization, Gaussian-process surrogates, active learning, uncertainty quantification, and constraint handling are central. This is a better fit for Practicum than generic predictive maintenance.

### 2.4 Reinforcement learning: real but bounded

The [reinforcement-learning literature review for semiconductor manufacturing](https://web.engr.oregonstate.edu/~jonesm25/writing/RL%20in%20Semiconductor%20Manufacturing.pdf) identifies production scheduling and process control as major opportunities. The practical boundary is that direct fab control requires simulation, constrained actions, offline evaluation, safe fallback controllers, and human approval before deployment.

Implication for Practicum: do not start with “RL controls the fab.” Start with a controlled virtual process environment in which every proposed experiment or control move is constraint-checked and measured.

## 3. Aerospace manufacturing: ontology, digital thread, and certifiable AI

Airbus is not semiconductor equipment, but it is strong evidence for how complex manufacturing organizations operationalize semantics and verification.

- The [OntoCommons Airbus demonstrator](https://ontocommons.eu/demonstrators/airbus-design-and-manifacturing) uses ontologies to improve interoperability, represent domain/process knowledge, support trade-off decisions, and preserve decision traceability in aircraft assembly and industrial-system design.
- [An Ontology-based Engineering system to support aircraft manufacturing system design](https://doi.org/10.1016/j.jmsy.2023.02.012) uses knowledge graphs and generative algorithms over MBSE artifacts to generate manufacturing-system alternatives and evaluate them through simulation.
- [Airbus Skywise](https://www.airbus.com/en/newsroom/press-releases/2017-06-airbus-launches-skywise-aviations-open-data-platform) integrates operational, engineering, maintenance, configuration, sensor, and technical-documentation data into a common operational platform.
- [TrustME](https://www.research.airbus.com/en/trustme) focuses on trustworthy AI in aviation manufacturing: traceability, verification and validation, safety, and certification-oriented architectures.

Implication: in hard-tech production, the ontology is not a retrieval accessory. It is part of the environment model: it defines valid objects, relations, evidence, actions, and traceability requirements. Certification and verification are product constraints, not compliance decoration.

## 4. Materials AI: inverse design and autonomous experimentation

### 4.1 Large-scale computational discovery

[Scaling deep learning for materials discovery](https://www.nature.com/articles/s41586-023-06735-9) reports graph networks trained at scale, 2.2 million candidate stable structures, and hundreds of structures independently realized experimentally. The important point is not the headline count; it is the pipeline connecting generative/search methods, first-principles verification, and downstream learned potentials.

### 4.2 Autonomous laboratories

[The A-Lab](https://www.nature.com/articles/s41586-023-06734-w) closes the experimental loop for solid-state synthesis. Literature-trained models propose recipes, active learning updates from outcomes, robots execute experiments, and diffraction results determine success. It synthesized 36 of 57 targets in 17 days, a 63% success rate in the reported campaign.

Implication: the scientifically meaningful agent loop is not “read papers and chat.” It is design → experiment → measurement → update → next experiment, with explicit evidence at every step.

### 4.3 Inverse design with constraints

[Deep reinforcement learning for inverse inorganic materials design](https://www.nature.com/articles/s41524-024-01474-5) uses RL to propose compounds under property and synthesis objectives while respecting chemical validity constraints such as charge neutrality and electronegativity balance.

[AI-assisted polymer design](https://www.nature.com/articles/s41578-024-00708-8) frames materials informatics as forward prediction, inverse design, candidate generation, and application-specific criteria.

Implication: valid generation is constrained generation. The oracle can include chemical validity, thermodynamic plausibility, synthesis feasibility, or downstream simulation.

## 5. Biomanufacturing: low-data, uncertainty-aware control

Biomanufacturing is useful because it makes the low-data problem explicit.

- [Reinforcement learning under model risk for fermentation control](https://export.arxiv.org/pdf/2101.03735) treats fermentation stopping as a model-based RL problem under stochastic biological dynamics and parameter uncertainty.
- [Policy optimization in dynamic Bayesian network hybrid models](https://pubsonline.informs.org/doi/10.1287/ijoc.2022.1232) uses causal hybrid models for low-data biomanufacturing control.
- [Hybrid model-based RL for cell therapy manufacturing](https://arxiv.org/html/2201.03116v2) combines mechanistic knowledge, probabilistic graphical models, heterogeneous process data, and uncertainty-aware Bayesian RL.
- [Bayesian optimization in bioprocess engineering](https://pmc.ncbi.nlm.nih.gov/articles/PMC12067035/) reviews Bayesian optimization as a way to balance exploration and exploitation when experiments are costly.

Implication: the RL/ML problem is inseparable from uncertainty. If the model does not know what it does not know, the policy is unsafe. Domain packs should represent uncertainty, experiment cost, and model risk explicitly.

## 6. Scientific agents are still weak — which is the opportunity

Benchmarks show that end-to-end scientific agents remain unreliable.

- [ScienceAgentBench](https://proceedings.iclr.cc/paper_files/paper/2025/file/f12b4df26344f3be803c06b555252efe-Paper-Conference.pdf) reports that the best evaluated agent solves only 32.4% of tasks independently and 34.3% with expert-provided knowledge.
- [AstaBench](https://doi.org/10.48550/arxiv.2510.21652) argues that agents remain far from solving scientific research assistance despite progress on isolated capabilities.
- [SciToolAgent](https://www.nature.com/articles/s43588-025-00849-y) uses a scientific tool knowledge graph to select and execute tools across biology, chemistry, and materials workflows.
- [Autonomous Science Bench](https://asb.open-ssi.org/paper.pdf) evaluates budgeted design-build-test-learn campaigns in biology, chemistry, and materials science. Agents must choose experiments under a budget, learn from measurements, and satisfy separate discovery and learning gates.

Implication: the bottleneck is not only model intelligence. It is the reliability of tools, environment state, experiment selection, evidence, evaluation, and repair. That is exactly the layer Practicum is meant to own.

## 7. What frontier models can currently do

The benchmark evidence supports a narrow conclusion: frontier agents are becoming strong at machine-learning engineering, but remain weak at evidence-bounded scientific discovery.

- [MLE-bench](https://github.com/openai/mle-bench/) measures end-to-end machine-learning engineering across 75 Kaggle competitions. On the official leaderboard snapshot reported in the repository, an AIBuildAI harness using Claude Opus 4.6 reached 63.11% any-medal performance over the full suite with a 24-hour budget. This is strong evidence that frontier agents can prepare data, train models, run experiments, and iterate in competition-shaped ML workflows. It is not evidence that they can autonomously conduct scientific research.
- [MLAgentBench](https://proceedings.mlr.press/v235/huang24y.html) reported Claude v3 Opus as the best evaluated agent at 37.5% average success. The important result is the variance: success reached 100% on well-established older tasks but fell to 0% on some newer Kaggle-style tasks. The bottleneck is not only coding; it is long-horizon experiment planning and hallucination control.
- [ScienceAgentBench](https://proceedings.iclr.cc/paper_files/paper/2025/file/f12b4df26344f3be803c06b555252efe-Paper-Conference.pdf) reports much lower performance on data-driven scientific discovery. The original paper's best agent solved 32.4% independently and 34.3% with expert-provided knowledge. The current [HAL leaderboard](https://hal.cs.princeton.edu/scienceagentbench) shows the same regime: top results are around one-third task success, with Claude Opus 4.1 rows around 26–27% depending on settings.
- [D3-Gym](https://arxiv.org/html/2604.27977v3) reports a useful separation: Claude Opus 4.6 achieved 36% evaluation success but only 78.66% execution success on a sampled scientific-task subset. Even when code runs, scientifically correct outputs remain much harder.

Implication: Opus-class models are already useful as experiment operators and ML engineers under strong harnesses. They are not autonomous scientists. The marginal value of a domain pack is therefore not making the model sound smarter; it is making the environment, tools, constraints, evidence, and evaluation reliable enough that model capability can be measured and improved.

Ontology enters here as the machine-readable boundary around the model: valid tools, valid inputs, object relations, experiment state, provenance, constraints, and admissible actions. Without that structure, the agent can produce plausible programs or explanations while silently violating the scientific workflow. With it, failures become typed and repairable, and successful trajectories become reusable training evidence.

## 8. Cross-domain pattern

Across semiconductor, aerospace, materials, and bio, the same architecture appears:

```text
domain objects + constraints
        ↓
experiment/action proposal
        ↓
simulator, solver, instrument, workflow, or oracle
        ↓
measurement and uncertainty
        ↓
repair, next experiment, or policy update
        ↓
verified trajectory and reusable training signal
```

The domain-specific model matters, but the reusable control-plane problems are consistent:

1. represent the valid action space;
2. constrain proposals before execution;
3. execute against an independent checker;
4. preserve evidence and provenance;
5. measure repeated reliability rather than single-pass success;
6. convert verified outcomes into training signal.

## 9. Consequences for Practicum domain packs

### Priority A: virtual process optimization pack

This is the strongest next wedge because it matches the semiconductor/materials/bio evidence and can be implemented offline.

Task shape:

- given a noisy simulator or surrogate process environment;
- choose the next process parameters under an experiment budget;
- satisfy one or more target metrics;
- respect hard parameter constraints;
- justify or revise choices based on measured outcomes.

Oracle checks:

- parameter bounds and constraint satisfaction;
- experiment budget;
- valid measurement acquisition;
- final target achievement;
- reproducibility of the experiment trace.

Metrics:

- cost-to-target;
- experiments used;
- constraint violations;
- invalid action rate;
- pass^k reliability;
- comparison against random search, fixed design-of-experiments, and Bayesian optimization baselines.

### Priority B: scientific tool orchestration pack

Inspired by SciToolAgent and ScienceAgentBench, but narrower:

- select the correct computational tool for a scientific subtask;
- provide schema-valid inputs;
- run the tool in isolation;
- verify outputs against known analytical or simulated cases;
- repair input or tool selection when verification fails.

This tests whether agents can operate domain tools reliably before claiming autonomous discovery.

### Priority C: uncertainty-aware bioprocess/materials control pack

- low-data sequential decision-making;
- model uncertainty represented explicitly;
- stopping or harvesting decisions;
- safe fallback behavior when uncertainty is high;
- comparison against human-inspired heuristics and Bayesian baselines.

### Not the first wedge

Avoid starting with broad fab operations or full autonomous science. Those environments have too many moving parts to isolate whether the agent, oracle, or environment model failed. The first scientific/industrial pack should be small enough to replay and adversarially inspect.

## 10. What this changes in the post-training loop

The process-optimization and experiment-selection tasks generate a richer trajectory type than patch repair:

```text
initial belief/state
→ proposed experiment/action
→ constraint check
→ simulator or instrument outcome
→ updated belief/state
→ next proposal
→ final target verdict
```

This supports the same post-training stages described in [agent-posttraining-applied.md](agent-posttraining-applied.md), but with more meaningful action-selection behavior:

- verified experiment campaigns become SFT data;
- invalid or wasteful experiment sequences paired with improved campaigns become DPO data;
- cost-to-target and constraint satisfaction become verifiable rewards;
- strict pass^k tests whether the policy is reliably economical, not merely lucky once.

## 11. Boundaries

- This document does not claim Practicum currently implements semiconductor, materials, aerospace, or biomanufacturing packs.
- References to companies and papers are evidence of research direction, not endorsements or indications of access to proprietary data.
- Synthetic simulators are useful for controlled evaluation, but they are not evidence of performance on real tools or production processes.
- The first measurable milestone should be a small virtual process optimization pack with deterministic replay and baseline comparisons, not a broad “scientific discovery agent.”
