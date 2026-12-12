# Ontology engineering foundations

This document grounds Practicum's ontology work in the formal discipline behind it: knowledge representation and reasoning (KR), database theory, and operational ontology engineering. It exists because "ontology" is used loosely in industry to mean anything from a folder hierarchy to a knowledge graph, while the actual discipline is older, formal, and directly relevant to how agent environments, verifiers, and evidence are designed.

This is a reference map, not a claim that Practicum implements these techniques today.

## 1. What the discipline is

Ontology engineering is not data science. Data science extracts knowledge from datasets through statistical methods. Ontology engineering formalizes a domain's entities, relations, constraints, and inference rules so that humans and machines can reason over data consistently. Its academic homes are:

- **Knowledge representation and reasoning (KR)** — description logics, existential rules, logic-based knowledge bases.
- **Database theory** — data integration, schema mappings, ontology-mediated query answering, provenance.
- **Formal ontology** — upper ontologies and domain axiomatizations (BFO, IOF for manufacturing).
- **Security modeling** — lattice-based access control, releasability, object-level policy.

The classic definition: an ontology is a formal, explicit specification of a shared conceptualization (Gruber 1993; Staab & Studer 2009). "Formal" means machine-interpretable with precise semantics, not merely structured.

## 2. Theoretical foundations: existential rules and ontology-based data access

The central theoretical problem relevant to operational ontology work is **ontology-based data access (OBDA)**, also called ontology-mediated query answering: given incomplete data plus domain knowledge, answer queries as if the implicit knowledge were explicit — returning only *certain answers*, those true in every model of the data plus ontology.

Primary references, in reading order of increasing depth:

1. **Mugnier & Thomazo, "An Introduction to Ontology-Based Query Answering with Existential Rules," Reasoning Web 2014, LNCS 8714, pp. 245–278** — [PDF](https://www.lirmm.fr/~mugnier/ArticlesPostscript/RW-existential-rules.pdf). The standard tutorial. Covers existential rules (Datalog±), the chase, decidability properties, and the relationship to lightweight description logics.
2. **Thomazo, "Ontology-Based Query Answering: The Basics"** — [slides](https://www.di.ens.fr/michael.thomazo/obqa.pdf). Shorter orientation to the same material.
3. **Xiao et al., "Ontology-Based Data Access: A Survey," IJCAI 2018** — [PDF](https://ijcai.org/Proceedings/2018/0777.pdf). The OBDA paradigm: ontology + mappings + sources; FO-rewritability; OWL 2 QL and the DL-Lite family.
4. **Bienvenu, ten Cate, Lutz, Wolter, "Ontology-Based Data Access: A Study through Disjunctive Datalog, CSP, and MMSNP," ACM TODS** — [DOI](https://doi.org/10.1145/2661643). The deep end: expressive power, rewritability, and complexity dichotomies of ontology-mediated queries.
5. **Keet, "An Introduction to Ontology Engineering"** — [open textbook](https://people.cs.uct.ac.za/~mkeet/files/OEbookV1.pdf). Broader coverage: description logic primer, TBox/ABox/RBox, ontology lifecycle and methods.

Key concepts, stated precisely because industry usage is sloppy:

- **Tuple-generating dependencies (TGDs)**: rules of the form ∀x φ(x) → ∃y ψ(x,y). They are the shared core of schema mappings, data integration, and existential rules. A constraint like "every service procedure applies to some equipment configuration" is a TGD.
- **The chase**: the procedure that applies rules forward to materialize implied facts. Termination of the chase is the central decidability problem; most of the field's technical results are syntactic conditions (guardedness, stickiness, wardedness) that guarantee termination or decidability.
- **FO-rewritability**: whether an ontology-mediated query can be rewritten into a plain first-order (SQL) query over the raw data. When possible, query answering has data complexity AC⁰ — ontology-aware answers at plain database cost. The OWL 2 QL profile exists precisely to guarantee this. This is the canonical example of the field's core tradeoff: expressiveness versus computational tractability.
- **Certain answers**: query results true in *all* models consistent with the data and ontology. This is the formal version of "do not hallucinate beyond what the evidence entails" — directly analogous to what verifiers enforce on agent claims.

## 3. Supporting theory: time, provenance, identity, uncertainty

Operational ontology for dynamic environments requires four further bodies of theory, each a research field in its own right:

- **Bitemporal modeling** — valid time versus transaction time (Snodgrass, *Developing Time-Oriented Database Applications in SQL*, 1999, freely available from the University of Arizona). Time-critical domains require modeling when a fact was true in the world separately from when the system learned it. Reports about physical state have half-lives; a stale observation is noise, not data.
- **Probabilistic record linkage / entity resolution** — Fellegi & Sunter, "A Theory of Record Linkage," JASA 1969. Multiple sources describe the same entity differently; the ontology must support resolution rather than assume clean keys.
- **Provenance theory** — Green, Karvounarakis, Tannen, "Provenance Semirings," PODS 2007. Formal models of where data came from and how it was derived; the database-theory foundation beneath evidence lineage.
- **Uncertainty representation** — see defense section below; uncertainty is a first-class schema property, not an application afterthought.

## 4. Operational ontology: the Palantir pattern

Palantir's published architecture is the industrial reference for ontology as an operational control plane rather than a semantic layer. Key documents:

- [Ontology core concepts](https://www.palantir.com/docs/foundry/ontology/core-concepts) — object types, properties, link types, action types.
- [The Ontology system](https://www.palantir.com/docs/foundry/architecture-center/ontology-system) — the architectural claim: the ontology models **decisions, not merely data**, through the four-fold integration of **data, logic, action, and security**. "Semantics must be paired with kinetics." Explicitly: "The Ontology is not a semantic layer."
- [Action types](https://www.palantir.com/docs/foundry/action-types) — actions as validated transactions over objects, with parameter constraints, permission checks, side effects, and write-back to operational systems.

The structural point that most industry imitators miss: object types are nouns, but **action types are verbs**, and decision support requires both. A system that only integrates data into objects and links — however clean the graph — is a read model. Operational ontology additionally defines what transformations are admissible, under whose authority, with what validation, and with what write-back consequences.

Mapping to Practicum concepts:

| Operational ontology | Practicum |
|---|---|
| object types / properties / links | domain-pack fixture objects and relations |
| action types with validation rules | solver action space; oracle-admissible operations |
| logic attached to actions and objects | independent verifiers |
| security, permissions, audit | isolated execution workspace; solver-role information hiding |
| lineage and provenance | evidence bundles with hashed artifacts and replay |

## 5. Contested environments: defense data modeling as the extreme case

Military intelligence fusion is the most demanding published use case for operational ontology, because it forces properties that benign enterprise settings can ignore. It is useful to Practicum not as a target domain but as a stress test of what evidence-aware ontology design means. References:

- **NATO STANAG 2511 / URREF** — [URREF reliability versus credibility in information fusion](https://doi.org/10.5281/zenodo.22660). Source reliability (A–F) and information credibility (1–6) are independent graded axes carried as metadata on every information item. The URREF ontology formalizes uncertainty representation for fusion systems.
- **ONTO-CIF** — [Semantic Frameworks to Enhance Situation Awareness for Defence and Security Applications](https://hal.science/tel-03347626) (PhD thesis). A formal ontology built from NATO standardization documents, centered on the pentagram concepts Event, Place, Organization, Person, Equipment, with procedures for credibility assessment from correlation between information items.
- **C2COE, "No Trust, No Command: Rethinking MDO C2" (2026)** — [PDF](https://c2coe.org/wp-content/uploads/Library%20Documents/Articles/20260831%20Luzeaux%20Rethinking%20MDO%20C2.pdf). Requirements for federated data fabric under intermittent connectivity: lineage, provenance, handling markings, entity resolution across sources, machine-consumable constraints (rules of engagement, safety boundaries) for automated checking, and — critically — mechanisms to **distinguish absence of data from adversarial manipulation of data**.

The transferable lessons for any high-stakes domain, including scientific experiment environments:

1. **Provenance and confidence are first-class schema properties**, not annotations added later. Every observation carries where it came from, when it was valid, and how much it can be trusted.
2. **Missing data is informative** and must be representable as such, distinct from negative data.
3. **Constraints must be machine-consumable artifacts** so that checking is automated, explainable, and traceable — the same requirement Practicum places on oracles and verifiers.
4. **Edge reality defines the schema.** If the ontology is not designed around how data is actually produced at the edge (formats, rates, noise, intermittent connectivity), the schema is decoration.

## 6. Relationship to the scientific-industrial landscape

This document complements [scientific-industrial-ai-landscape.md](scientific-industrial-ai-landscape.md) and the implementation-mechanics treatment in [ontology-grounded-environments.md](ontology-grounded-environments.md). That document establishes what expensive-experiment domains need (verifiable experiment selection, process optimization, evidence-bounded inference). This document supplies the representational theory for how objects, actions, evidence, and constraints should be modeled so that those experiments and actions can be verified at all.

The connection is not accidental: ontology-mediated query answering's "certain answers" semantics — report only what is entailed in every model consistent with the evidence — is the logical version of evidence-bounded inference, the exact capability scientific-agent benchmarks show models still lack.

## 7. Data engineering as the integration layer

Theory aside, the dominant cost of operational ontology in practice is data engineering: parsing what sources actually emit and mapping it into the schema. In semiconductor equipment environments the source physics is defined by standards — SECS/GEM (SEMI E4/E5/E30/E37) for equipment-to-host communication, OPC UA for industrial interoperability, ISA-95 for enterprise-control integration. Equipment logs, PLC traces, recipes, and maintenance records each live in different systems with different vocabularies, and none of it arrives clean. In ontology terms this is the mapping layer of OBDA — the declarative connection between source schemas and the conceptual schema — and it is where most project effort actually goes. Schema design that ignores this layer is decoration: the ontology must be shaped by what sources can actually produce, at what rates, with what noise.

## 8. Reading guide and depth assessment

Two different mathematical cores are involved in Practicum's overall direction, and they should not be conflated:

- **Ontology/KR side (this document)**: discrete mathematics and logic — first-order logic syntax and semantics (models, entailment, satisfiability), relational algebra and Datalog, complexity-theory literacy (data complexity, combined complexity, why DL-Lite is tractable and full OWL is not), graph theory. The existential-rules literature (references 1–4 in section 2) is readable with this base. The research frontier (proving new decidability or rewritability results) requires much more, but reading and applying the theory does not.
- **Scientific-computing side (the landscape document)**: continuous and probabilistic mathematics — inverse problems, numerical optimization, PDE-constrained methods, Bayesian inference, Gaussian processes, uncertainty quantification. This is the KLA/ASML/Lam research core.

Practicum's infrastructure position sits deliberately at the intersection: the control plane needs the logic/discrete core deeply, and the continuous/probabilistic core at literacy level sufficient to understand what simulators and verifiers compute. Domain-depth continuous mathematics is the domain expert's side of the interface; the control plane's job is to make their models, constraints, and evidence machine-checkable and replayable.

## 9. Boundaries

- Section numbering note: this document's section 7 was added after initial publication.
- This document does not claim Practicum implements existential rules, OWL reasoning, bitemporal storage, or defense-grade provenance today. Current domain packs use far simpler object models.
- The defense references are included as stress-test evidence for evidence-aware schema design, not as a target domain.
- Palantir documentation describes a commercial system; references are architectural evidence, not endorsement, and no proprietary information is involved.
