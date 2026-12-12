# What ML Looks Like at the Equipment Physics Frontier — and How Palantir Actually Entered Manufacturing

*Research notes. Sources are primary (ASML JDs, arXiv, IEEE, Palantir docs, case studies).*

## 1. What ASML-grade ML actually is — far beyond anomaly detection

Anomaly detection on telemetry is the shallow end. The actual ML surface of a
lithography equipment maker, reconstructed from ASML role postings and the
current literature:

| Problem | Mathematics | Why it's hard |
| --- | --- | --- |
| **Scatterometry / optical metrology inversion** | inverse problems: infer grating geometry (CD, sidewall angle, overlay) from optical spectra | ill-posed; physics model is expensive; nm-level accuracy requirements |
| **EUV mask diffraction forward simulation** | EM wave propagation through multilayer masks; neural operators replacing waveguide/FEM solvers (arXiv 2507.04153) | OPC loops need thousands of sims; rigorous solvers are hours each |
| **Scanner calibration** | statistically correct parameter inference across coupled subsystems — stages, optics, thermal | drift, cross-coupling, the model class itself is uncertain |
| **Warpage / packaging surrogate models** | DeepONet operator learning (IEEE 2025) | nonlinear thermo-mechanical behavior |
| **Fab control loops** | optimization over process recipes under constraints; run-to-run control | verifiable correctness matters more than accuracy |

The recurring mathematical core: **inverse problems + statistically correct
parameter inference + numerical optimization under hard accuracy/latency
budgets**. The ML era contribution is the surrogate: train a neural operator
to replace the expensive forward solver, then run inversion in real time.
This is the opposite of "fit a gradient booster on sensor logs" — the model
must respect physics, because the physics is the product.

## 2. How Palantir actually entered manufacturing — including the equipment layer

Reconstructed from Palantir's own docs, the Skywise case, and an independent
implementation case study (BD Emerson):

**Step 1 — one ontology over everything.** Core objects: asset, facility,
work order, inspection, sensor stream, part, BOM item. Pipelines ingest
sensor readings and maintenance updates continuously, with data quality and
freshness enforced at ingestion. Each asset carries its full history plus
live readings — the equipment is a first-class object in the graph.

**Step 2 — write decisions back.** The part people miss: Foundry is not a
dashboard. The whitepaper's phrase is that you "analyze it and **write
decisions back to the relevant systems**." That is the kinetic layer —
actions. A predictive-maintenance model doesn't just score failure risk;
it *raises a prioritized work order with required parts attached*, inside
the same ontology, with audit trails.

**Step 3 — scenarios at the twin level.** Vertex (their simulation layer)
runs what-if analysis over connected assets: compare maintenance scenarios,
propagate effects to production. The digital twin claim is operational, not
marketing geometry.

**Step 4 — AIP on top.** Planners talk to it in natural language; the
ontology constrains what the agent can do — every recommendation explainable
because every object and action is typed. Pilot timeline in the documented
case: **eight weeks** from manual logs to live system.

So yes — they absolutely touched equipment. Aircraft sensor streams (Skywise),
production-line defect/work-order integration (A350), vibration/temperature
threshold-to-work-order loops (manufacturing maintenance). The equipment
enters the ontology as objects with time-series attached; physics stays in
the models; decisions materialize as typed actions.

## 3. Implication for practicum's domain direction

The freight-network pack stays as an oracle-verification exercise, but the
next scientifically aligned wedge should be narrower than a broad equipment
object graph: **virtual process and experiment optimization**. The agent
proposes process parameters or the next experiment under a fixed budget; hard
constraints are checked before execution; a simulator or surrogate returns
measurements with uncertainty; the outcome is replayable. This mirrors the
strongest public evidence in semiconductor process development, materials
autonomous experimentation, and biomanufacturing control: sequential
decision-making under expensive experiments.

Broader fab-equipment operations remain a later domain-pack direction, using
ISA-95/SEMI-vocabulary-aligned synthetic objects such as tools, chambers,
recipes, lots, sensors, maintenance states, and configuration revisions. That
layer should come after the smaller optimization environment proves that the
oracle, evidence, and repeated-trial evaluation loop are meaningful.

The expanded primary-source map is in
[scientific-industrial-ai-landscape.md](scientific-industrial-ai-landscape.md).
