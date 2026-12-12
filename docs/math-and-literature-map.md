# Math and literature map

This document is the project's implementation constitution for mathematical depth, modeled on the operating discipline demonstrated by tangency-labs/fieldcraft: **no implementation without a named mathematical basis and primary literature; no citation without verification**.

## Rules (adopted verbatim in spirit)

1. Every implemented component names the mathematics it implements and the papers/standards it follows, in this file or in the module's own documentation.
2. Citations are verified before inclusion: DOIs resolved, titles/authors checked against Crossref or the publisher. No citation from memory.
3. License hygiene before reading anyone's implementation: MIT/BSD/Apache/ISC/MPL/public-domain code may be read for reference; GPL-family, non-commercial, or license-less code is not opened. Methods are re-implemented from papers, and anything adapted is recorded in attribution.
4. Verification evidence cites the reference value, the tolerance, and the reason for the tolerance — never bare pass/fail where a numeric comparison exists.

## Component → mathematics → literature anchor

| Component | Mathematical basis | Depth required | Literature anchor |
|---|---|---|---|
| Verifier/oracle contracts | type theory, constraint validation semantics (SHACL), certain-answers logic | moderate — read formalism precisely | [ontology-grounded-environments.md](ontology-grounded-environments.md); SHACL spec |
| Ontology layer (schema, derivation rules) | first-order logic, Datalog, tuple-generating dependencies, existential rules, the chase, decidability classes | deep reading, moderate application | [ontology-engineering-foundations.md](ontology-engineering-foundations.md) — Mugnier–Thomazo, OBDA survey |
| Source/data integration | schema mappings, ontology-based data access | moderate | Ontop/Graal as reference implementations (section below) |
| pass^k reliability evaluation | binomial reliability, repeated-trial statistics | low — implemented | [agent-posttraining-applied.md](agent-posttraining-applied.md) |
| Post-training loop (SFT/DPO/RLVR) | KL-constrained reward maximization, Bradley–Terry preference model, policy gradient, group-relative advantage | deep — implementable from scratch | [agent-posttraining-applied.md](agent-posttraining-applied.md) |
| Virtual process/experiment domain pack (roadmap) | Gaussian processes, Bayesian optimization, acquisition functions, estimation theory (Fisher information, CRLB) | deep | [scientific-industrial-ai-landscape.md](scientific-industrial-ai-landscape.md) |
| Equipment data analysis (roadmap) | multivariate SPC (Hotelling T², PCA/SPE), change-point detection, state-space models, Kalman filtering, EWMA run-to-run control | moderate-to-deep | SEMI E10/E79/E120/E125 standards context; landscape doc |
| Simulator/surrogate oracles (roadmap) | inverse problems, adjoint methods, numerical optimization, uncertainty quantification | literacy-to-moderate — must judge what simulators compute, not reinvent them | landscape doc; FieldCraft as existence proof of verified-solver practice |
| Control/policy learning (roadmap) | MDP/POMDP, constrained MDP, model-based and offline RL, MPC as baseline | moderate — evaluate claims, implement baselines | landscape doc |

## Reference implementations (do not rebuild)

- **Ontop** (Apache-2.0) — ontology-mediated query answering in production form: relational sources exposed as virtual knowledge graphs, SPARQL→SQL rewriting, OWL 2 QL. The integration layer's reference.
- **Graal** (CeCILL, LIRMM graphik-team) — existential-rules toolkit from the theory's home laboratory: chase variants, query rewriting, rule analyser for decidable classes. The schema-CI concept (mechanical decidability checks on added rules) is borrowed from here.
- **pySHACL** — SHACL validation for the oracle layer.
- **XTDB** — bitemporal storage pattern (valid time / transaction time) for evidence and state history.
- **Palantir OSDK/foundry-platform-python** (Apache-2.0 API clients) — the ontology engine itself is closed, but the public API surface documents the action-type contract shape: typed objects, parameterized actions as first-class endpoints, per-ontology generated type-safe clients. That generated-client pattern is directly applicable to domain-pack interfaces.

## What this means for depth honestly

The project does not require inventing mathematics. It requires faithful implementation of published methods with verification against reference values — the FieldCraft standard. Depth is asymmetric by design: deepest in the ontology/logic core (the control plane's own mathematics), implementable in post-training, literate in the continuous mathematics of domain simulators, which domain experts supply.
