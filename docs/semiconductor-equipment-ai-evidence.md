# Semiconductor equipment AI: production evidence map

Verified 2026-12-13. This document maps what semiconductor equipment AI actually looks like in production — from patents (which reveal production architecture that papers hide), deployed-system papers, and vetted reviews. Author/source vetting per project rules: assignee-verified patents, fab-embedded research groups (MIT, UC system), equipment-vendor research arms, and peer-reviewed production deployments. Complements [semiconductor-equipment-standards.md](semiconductor-equipment-standards.md) (interface standards) and [scientific-industrial-ai-landscape.md](scientific-industrial-ai-landscape.md) (research landscape).

## 1. Production architecture evidence from patents

Patents are the best public evidence of how production systems are actually structured, because they must disclose the architecture in claims.

### Applied Materials — the APC/FDC separation of concerns

- **US7337019B2, "Integration of fault detection with run-to-run control" (granted 2008)** — [patent](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7337019). The central architectural fact of production APC: **the R2R control model and the FDC model are distinct models with explicit interaction rules**. Data acquired during fault conditions is excluded from feedback — adapting the controller on fault-corrupted data is architecturally prevented, not merely discouraged. Fault detection models can themselves be parameterized by recipe setpoints that the controller modifies, so the two models interact but never merge.
- **US7477960B2, "FDC using a run-to-run controller"** — [patent](https://patents.google.com/patent/US7477960B2/en). The FDC model predicts dependent process parameters from recipe + chamber state + wafer state; the measured vector is compared against the prediction; exceeding a threshold declares the fault. FDC is model-based residual analysis, not raw limit checking.
- **US7587296B2, "Adaptive multivariate fault detection"** — [patent](https://patents.google.com/patent/US7587296B2/en). Production drift adaptation: univariate statistics of the multivariate model are adapted **selectively** — a change is applied only if it exceeds a threshold, and only for a subset of variables. Uncontrolled adaptation is as dangerous as no adaptation.
- **US11054815B2 (2021), unsupervised-to-supervised FD conversion** — production ML lifecycle: runs are grouped from qualitative outcomes, sensor peer groups are formed, and the system ranks which sensor types matter for which group. Model improvement is structured as a cost-reduction problem, not a research project.

### Lam Research — the data engineering architecture

- **US20220206996A1, "Data capture and transformation to support data analysis and machine learning"** — [patent](https://patents.google.com/patent/US20220206996A1/en). T tools × N chambers, each chamber controller receives heterogeneous-format data and formats it into a **common table-like structure with contextual data in rows**. This is the equipment-data integration layer in production form: per-chamber edge formatting into a uniform contextual schema — the industrial version of the mapping layer described in [ontology-engineering-foundations.md](ontology-engineering-foundations.md).

## 2. FDC and virtual metrology: what production evidence shows

### Deployed multivariate SPC

- **Intel production deployment of MVFD** — [ISSM 2005](https://doi.org/10.1109/issm.2005.1513383). Eight-dimensional PCA-based multivariate fault detection on a medium-current implanter: Hotelling T² charts plus contribution plots as an online excursion alert system. Explicitly detected problems univariate SPC could not. This is production evidence that the T²/SPE/contribution structure documented in this repo is what actually runs.
- **MIT simultaneous detection+classification** — [Goodlin et al., ECS 2002](https://mtlsites.mit.edu/researchgroups/Metrology/PAPERS/ECS02-FDC-Goodlin.pdf). Fault-specific control charts using Fisher linear discriminant directions: each fault class is a direction in tool-state space chosen for maximum separation from normal operation. Detection and classification in one step, validated on industrial plasma etcher data.
- **MORDA at Qimonda Dresden 300mm** — [ACM 1481381](https://dl.acm.org/citation.cfm?id=1481381). Offline multivariate analysis (PCA/PLS/batch modeling) as the complement to online FDC: root-cause diagnosis of low-yielding wafers that classical FDC could not explain. Production FDC is two-layer — fast online detection, deep offline diagnosis.

### Virtual metrology — honest state of the art

- [ESWA 2024 review](https://doi.org/10.1016/j.eswa.2024.123559) and the [plasma-etch VM review covering 105 studies 2012–2025](https://doi.org/10.1007/s00170-026-19625-x) converge on the same open problems: sparse labels, model drift across maintenance cycles, chamber transferability, absent benchmarks, uncertainty reporting, APC integration. The core regression is "costly-to-measure quality from always-available tool variables," and the reviews emphasize that **compact physically-meaningful representation, not model sophistication, is the bottleneck**.
- Key production constraints (QUB review): models must retrain constantly because products are added monthly and tools change over maintenance cycles; interpretability is required because the same variables feed FDC root-cause analysis.

## 3. Chamber matching — a solved-form but unsolved-practice problem

- Statistical framework evidence: the golden/reference chamber pattern with **equivalence testing** (not merely difference testing), multiple-comparison correction (Dunnett against the reference), variance homogeneity tests, and pairwise means testing — see the [statistical framework patent application 20190198405](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/20190198405) and the Applied Materials JMP analysis practice document.
- [IEEE TSMC-C 2011](https://doi.org/10.1109/tsmcc.2011.2161669): mining key features of sensor profiles to diagnose golden-vs-inferior chamber mismatch, with an R²-vs-p-value synopsis chart for systematic inference **without interrupting production**.
- [WSC 2018](https://www.informs-sim.org/wsc18papers/includes/files/319.pdf): the full loop — detect mismatch from FDC sensor data and metrology, then use virtual metrology to quantify recipe adjustments for R2R control that re-match the chambers. Chamber matching is where FDC, VM, and R2R control compose into one system.
- Commercial reality: BISTel/Synopsys sell chamber-matching products. This is a productionized pain with budget behind it.

## 4. Wet process and cleaning — the mid-tier equipment domain, evidenced

For Korean mid-tier equipment makers (cleaning, wet process, coat/develop), the published process-control evidence:

- **DOE is the established method**: [SC-1/megasonic DOE study](https://digital.library.unt.edu/ark:/67531/metadc1400185) — megasonic power is the dominant particle-removal factor; chemistry ratio and temperature modify it; immersion time is not significant. Classic factorial analysis with randomized run order.
- **The core optimization tension is inherent**: particle removal efficiency (PRE) scales with megasonic power, but so does feature damage from cavitation. [Evaluation of megasonic systems](https://sensorprod.com/wp-content/uploads/2023/08/wp_emc.pdf): no tool achieved high PRE with low damage at 70nm line widths; wafer-level patterns are tool-specific. This is a genuine multi-objective constrained optimization — maximize PRE, minimize damage, minimize substrate etching — exactly the shape of problem the virtual-process-optimization domain pack targets.
- Physics detail that matters for modeling: sub-micron particles are van der Waals-bound and need acoustic cavitation/streaming to remove; dissolved gas content (e.g. carbonated ammonia) modulates the cavitation damage/PRE tradeoff; sonoluminescence is a measurable proxy for transient cavitation intensity ([Arizona repository](https://repository.arizona.edu/handle/10150/306364)).

## 5. OPC UA versus SEMI — harmonization, not replacement

- No OPC UA companion specification exists for semiconductor equipment as of verification date. Research mapping exists at three levels — protocol, data model, semantics — from Agileo Automation/CEA-List ([ETFA 2021](https://doi.org/10.1109/etfa45728.2021.9613384), [ICPS 2020](https://doi.org/10.1109/icps48405.2020.9274791)), with SEMICON West 2024 presentations on SECS/GEM↔OPC UA bridging.
- Industry reality: equipment makers must comply with SEMI standards to sell equipment; OPC UA is gaining in sub-fab integration and as a higher-level integration layer toward MES/AI systems. The standards-first rule therefore reads: **SEMI information models are authoritative at the equipment boundary; OPC UA patterns are relevant above it.**

## 6. Simulator substrates for oracles — verified open-source existence proof

- **ViennaPS** (TU Wien, Christian Doppler Laboratory) — [SoftwareX 2025](https://doi.org/10.1016/j.softx.2025.102453). Open-source feature-scale etch/deposition topography simulator: sparse level-set geometry, Monte Carlo flux ray tracing, semi-empirical surface models calibrated against SEM/TEM. Companion **ViennaFit** automates calibration against experimental profiles with gradient-free optimizers and provides Sobol-index global sensitivity analysis. This is the strongest verified candidate for an open oracle substrate: a validated physics simulator with calibration tooling, from a national-lab-grade research group.
- **STwinner** — [Cell Device 2025](https://www.cell.com/device/abstract/S2666-9986(25)00339-4). Simulation-guided digital twin for plasma etching: calibrated TCAD + neural operator models, matched experiment-based workflow performance with 34% of the experimental data, transfer learning corrects the simulation-experiment mismatch. Direct evidence that surrogate-plus-correction is the economically right architecture.
- **ProcessTwin** — [EDTM 2024](https://doi.org/10.1109/edtm58488.2024.10511654). Reactor-scale × feature-scale coupled simulation calibrated with process data for unit processes (selective tungsten deposition, argon sputter etch).

## 7. Reinforcement learning in production — honest evidence, with numbers

- **The one verified production deployment: Micron/minds.ai multi-agent RL scheduling** — [WSC 2024](https://informs-sim.org/wsc24papers/cea104.pdf). Production results in Micron fabs: AI-assisted scheduling improved KPIs by ~2% on average with little downside. Critical production machinery around the model: agents retrain when performance deteriorates or times out; **a retrained agent is deployed only if it outperforms the current agent**; activation only when locally outperforming default dispatching rules. The model is small compared to the lifecycle machinery — exactly the control-plane thesis.
- **The validation/deployment gap is documented as the field's central problem** — [2025 literature review](https://www.tandfonline.com/doi/full/10.1080/21693277.2025.2582472): academic RL scheduling results lack validation and deployment approaches; recommended architecture combines classical dispatching rules with RL rather than replacing them.
- **Honest scaling calibration** — [Int. J. Adv. Manuf. Technol. 2025](https://link.springer.com/article/10.1007/s00170-025-16117-2): on benchmark models (Minifab, SMT2020) improvements are double-digit; on a real industry dataset the same methods yield up to 4% tardiness and 1% throughput improvement. Benchmark performance does not transfer linearly to production. Bottleneck-tool selection for the agent to control was crucial; diverse training data was needed for generalization across loading scenarios.

## 8. Wet-process patents - how process knowledge is actually encoded

Wet-cleaning patents show what process knowledge looks like when written down for protection, and therefore what a process ontology must be able to represent:

- **US11581205B2, damage-free mega/ultrasonic cleaning** - [patent](https://patents.google.com/patent/US11581205B2/en). Pulsed-power cavitation control: run power P1 for less than t1 (the time for bubble interior temperature to reach critical implosion temperature), then reduce to P2 for longer than t2 (cooling time), repeat. Process knowledge is encoded as **time-windowed parameter sequences tied to a physical state variable** - not as static setpoints.
- **US6039055A, dissolved gas concentration control** - [patent](https://patents.google.com/patent/US6039055A/en). Gas content of the cleaning liquid (10% of saturation to supersaturation) is monitored in real time and used as a **closed-loop control variable** for megasonic performance. Process parameters include things you cannot set directly but must measure and servo.
- **US7165563B1 (Lam Research), decoupling cavitation from acoustic power** - [patent](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7165563). Chamber pressure is adjusted to control cavitation independently of acoustic energy and chemistry - **decoupling coupled physics variables is itself the invention**. The control architecture's degrees of freedom are the intellectual property.
- **US20080163890A1, multi-transducer low-power operation** - [patent](https://patents.google.com/patent/US20080163890A1/en). Multiple transducers at low power density (<0.2 W/cm2) achieve >95% PRE in the single-bubble sonoluminescence regime - spatial distribution of the energy field is a process parameter, and the operating point is defined by which **physical regime** (single-bubble vs transient multi-bubble cavitation) the system is in.
- **EP2270838B1** - states the field's honest uncertainty: the importance of individual process parameters "is still not sufficiently clear," the physical mechanisms (Schlichting streaming, microstreaming, cavitation) "are still under debate," and the damage-free process window "narrows continuously." Even production physics here is partially characterized - which is why measurement and control precision dominate.

Consequence for schema design: a process recipe in this domain is not a flat parameter list. It is a **time-indexed sequence of parameter windows, conditional on measured physical state, with regime constraints** (which physical regime the operation must stay inside). The equipment ontology's recipe object must represent sequences, windows, conditions, and regime boundaries - flat key-value recipes lose exactly the content that constitutes the process knowledge.

## 9. Consequences for the Practicum equipment direction

1. **The two-model separation is a design invariant**: prediction/estimation models (FDC, VM) and control models (R2R, scheduling) are separate artifacts with explicit interaction rules — fault-corrupted data must never enter control feedback, and control actions must be gated on model health. This belongs in any equipment domain pack's constraint schema.
2. **Wet-process cleaning is the validated first virtual-process domain**: published DOE factor structure, an inherent multi-objective tradeoff (PRE vs damage vs etch), measurable physics proxies, and direct relevance to mid-tier Korean equipment makers.
3. **ViennaPS+ViennaFit is the leading oracle-substrate candidate** for a physics-backed virtual process environment; license and fidelity verification is a prerequisite before any adoption.
4. **RL evidence says: classical-first architecture**. RL enters as an augmentation gated by outperformance against default rules, with retraining and deployment gates. The control plane around the model is most of the system — which is the business this repository is in.
5. **Chamber matching composes FDC+VM+R2R** and is a productionized pain with commercial proof of budget — a candidate later domain task once the virtual process pack exists.

## 10. Lithography inverse problems - the ASML-grade mathematical core (2026-12-13)

The inverse-problems literature where ASML-ecosystem research lives, now mapped with primary sources:

**Inverse lithography / source-mask optimization (SMO)** - the canonical formulation is a regularized inverse problem: find pre-distorted input minimizing distance between printed image and target, min d(I0, T{U}), where the forward model T is convolution with the optical point-spread function composed with a sigmoid resist model. Explicitly ill-posed deconvolution, solved with regularization: augmented Lagrangian with variable splitting (HKU Optima group, Optics Express), variational level-set formulations with distance-regularized terms, pixel-based regularization enforcing near-binary manufacturable masks. The cost function structure - pattern fidelity term plus weighted regularization terms (total variation, aerial image quality, contrast) - is the template for constrained multi-objective inverse design.

**Scatterometry inverse reconstruction** - the metrology workhorse: forward model is rigorous coupled-wave analysis (RCWA) solving Maxwell equations on slabbed gratings; the inverse problem estimates profile parameters by minimizing weighted residual between measured and simulated spectra. Traditional methods: library search, nonlinear regression - sensitive to initial guess, computationally intensive from repeated forward-solver calls. ML era evidence (NIST comparison study): RBF surrogates and multi-output Gaussian process regression beat library lookup with as few as 32 training points, but uncertainty quantification differs critically - GPR posterior variance can overestimate parametric uncertainty. Accuracy AND uncertainty must both be addressed - direct support for the uncertainty-mandatory schema requirement. Sketch-guided neural networks (Optics Express 2024) relax the predefined-geometry constraint of classic inverse scattering.

**Industry-academia structure**: this research lives in SPIE proceedings and at imec (5,500 researchers), TU Delft Optics (ASML industrial partnership), Albany NanoTech (IBM/AMAT/TEL/ASML/Lam on-site), HKU Optima group. The holistic loop - scanner model calibrated by scatterometry feedback on printed wafers - is the industrial reference for oracle-corrected system architecture.

## Boundaries

- Patents describe claimed architecture, not necessarily shipped systems; they are evidence of production design intent and constraints, weighted accordingly.
- Patent claims predate current ML practice in some cases (2008-era); the architectural lessons persist because they are structural, not algorithmic.
- No claim that Practicum implements any of these systems. The wet-process and simulator items are research directions with verified evidence, not commitments with dates.
