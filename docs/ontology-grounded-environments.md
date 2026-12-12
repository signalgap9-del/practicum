# Ontology-Grounded Environments: The Oracle Infrastructure Layer

*Research synthesis on industrial ontology standards and what they mean for
practicum's next generation of oracles. Every claim cites a verifiable source;
inferences are marked.*

---

## 1. Why this document exists

Practicum's thesis is that **the oracle is the product** — agent quality is
bounded by the depth of mechanical verification. The infra-config domain
proves the pattern, but its oracles are rule-based: YAML schemas, policy
checks, structural invariants. The obvious question: what does oracle
infrastructure look like for domains where the knowledge itself is relational
— equipment hierarchies, process flows, quality chains?

The answer is not new. Manufacturing spent two decades building formal
ontology standards for exactly this, and NIST open-sourced much of the
machinery. This document is the dissection.

## 2. What NIST actually built (verified facts)

### OntoSTEP — 3D CAD data as knowledge graphs

STEP (ISO 10303) is the neutral exchange format for CAD product data — the
schema is written in EXPRESS, instances in Part21 files. NIST's OntoSTEP
project (Barbau et al., NISTIR 7561) defines the translation of EXPRESS
schemas into OWL ontologies, turning CAD product data into knowledge graphs
that support reasoning, inference, and SPARQL queries.

Crucially, the implementation is **open source and official**:
[`usnistgov/STP2OWL`](https://github.com/usnistgov/STP2OWL) — C++ translator
built on STEPcode, handling both schemas and instance files. The 2021 revision
(Kwon, Monnier, Barbau, Bernstein) fixed performance and flexibility problems
in the original.

### QIF — the quality ontology that closes the loop

QIF (Quality Information Framework, ISO 23952) is a feature/characteristic-
centric ontology of manufacturing quality metadata: what to measure (bill of
characteristics), how to measure (inspection plans, sampling points), with
what (measurement resources), and what came out (results, including point
clouds) — all semantically linked back to the MBD (model-based definition)
CAD model for traceability.

### The digital thread fusion work

Kwon et al. (2020) demonstrated fusing **as-designed** data (STEP) with
**as-inspected** data (QIF) through instance ontologies — linking what the
designer specified with what the metrology lab measured, using rules and
queries over the unified graph. This is the standards-based version of
"design intent vs. verified reality" — the same structure as solver output
vs. oracle verdict.

### CAD/CAPP feature ontologies

NIST's earlier feature-ontology work (KIF-based, predating OWL) tackled
design-feature vs. machining-feature mapping — the observation that designers
and process planners use incompatible feature vocabularies for the same part,
and interoperability requires explicit semantic mediation. Process planners,
they noted, agree on terminology far less than designers do — a permanent
warning about whose conceptualization an ontology encodes.

## 3. The verification stack these standards use

| Layer | Standard/tool | Role |
| --- | --- | --- |
| Schema definition | OWL 2 (profiles: EL, QL, RL), RDFS | classes, relations, axioms |
| Logical consistency | DL reasoners: HermiT, Pellet, ELK | is the schema itself contradictory? |
| Instance validation | **SHACL** (W3C 2017) | does the data satisfy the shapes? |
| Query | SPARQL | relational retrieval over the graph |

The load-bearing fact: **OWL's open-world assumption makes reasoners unable
to enforce completeness.** "Every chamber must have at least one sensor" is
not provable-by-absence in OWL — absence of evidence is not evidence of
absence. This is why SHACL exists: closed-world constraint checking over
instance graphs. For oracle purposes, SHACL is the verification layer;
reasoners are schema hygiene.

The structural parallel is exact: **SHACL shapes are to knowledge graphs what
verifier packs are to agent patches.** Generation and validation stay in
separate failure modes; the shape author is not the data producer. Whoever
writes the shapes is encoding requirements the data cannot argue with.

## 4. How agents consume ontologies (2026 practice)

The converged pattern is **MCP servers over SPARQL endpoints**, and the
published evidence carries a specific lesson:

- **TogoMCP** (Oxford *Database* journal) — 60+ life-science knowledge graphs
  behind MCP. Their central finding: agents fail at SPARQL not because of
  orchestration but because **they hallucinate predicates that don't exist**.
  The fix was concise schema-context injection plus a two-stage design:
  entity resolution first, schema-guided query generation second. Schema
  injection beats prompt cleverness.
- **Comunica MCP SPARQL** — generic SPARQL-over-MCP for public and private
  KGs, explicitly framed as neuro-symbolic AI integration.

Implication for practicum: an ontology-backed domain pack does not need
exotic infrastructure. It needs (a) the schema in the agent's context in a
compact form, (b) entity resolution as a distinct step, (c) SHACL as the
oracle for any mutation the agent proposes.

## 5. The Palantir pattern, as implementable mechanics

Palantir's operational ontology adds the layer academic ontologies lack:
**actions**. Public documentation shows the mechanics directly:

- Action types are first-class schema citizens (`defineCreateObjectAction`
  and siblings in the OSDK)
- `actionLevelValidation` attaches condition expressions that must hold
  before submission
- **Submission criteria** encode who may execute an action with which
  parameters — policy inside the schema, not around it
- The OSDK code-generates typed clients from the ontology — the type system
  becomes a projection of the ontology

The practicum reading: **the tool registry plus guardrails IS an action-type
layer.** `toolspec` definitions, precondition checks, and evidence recording
are the same architecture at smaller scale. The difference is that Palantir
makes it declarative data — versioned, diffable, auditable — rather than
imperative code. That is the upgrade path: guardrails as schema, not as
scattered checks.

## 6. NVIDIA auto-ontology: the bootstrapping question, answered honestly

[NVIDIA/auto-ontology](https://github.com/NVIDIA/auto-ontology) is real and
open: an LLM drafts an ontology from database schemas and query history
(default model nemotron-3.5-lightning-30b), human experts certify or correct
it, and the result is served through MCP/CLI/API with a portable
Apache-licensed YAML format.

The honest reading: drafting is the cheap part. **Certification is the
product** — the expert who can look at a draft ontology and say "this
relation is wrong, this class is a property not a class, this constraint is
missing" is doing the work the system cannot. Auto-ontology is a compiler
frontend; expert certification is the semantic analysis pass. Practitioners
who can certify are scarcer than systems that can draft.

## 7. What this means for practicum (inference, clearly marked)

*The following is judgment, not sourced fact.*

An ontology-grounded domain pack would look like:

```
fixtures/<domain>/
├── schema/           # OWL/Turtle mini-schema, aligned to relevant standards
├── shapes/           # SHACL shapes = the oracle layer
├── instances/        # synthetic instance graphs (generated, never customer data)
├── questions/        # natural-language benchmark items
└── oracle_config     # which shapes gate which mutation classes
```

The verification flow: agent proposes a graph mutation (or answers a query)
→ SHACL validation of resulting state → constraint violations become the
evidence bundle. The oracle never reads the agent's reasoning; it checks the
world state. Same invariant as infra-config, different mathematics.

Candidate domains are deliberately outside any employer's product surface.
Logistics/freight networks are the leading candidate: rich relational
structure (shipments, carriers, routes, capacity, hazmat constraints),
crisp invariants (a shipment cannot be in two places; capacity is
non-negative; routes must close), trivially synthesizable data, and zero
confidentiality exposure. Manufacturing equipment ontologies (ISA-95/IOF-
aligned) are the natural second candidate — higher career leverage, but
requires care to keep clear of employer IP.

## References

- Barbau et al., *OntoSTEP: Enriching Product Model Data Using Ontologies*,
  NISTIR 7561 — NIST publication archive
- Kwon, Monnier, Barbau, Bernstein (2021), *A new implementation of OntoSTEP*
  — NIST publication archive
- [`usnistgov/STP2OWL`](https://github.com/usnistgov/STP2OWL) — official
  open-source implementation
- Kwon et al. (2020), *Enriching Standards-Based Digital Thread by Fusing
  As-Designed and As-Inspected Data Using Ontologies* — NIST publication archive
- QIF overview — NIST/DMSC materials, ISO 23952
- NIST CAD/CAPP feature ontology (KIF-based) — NIST publication archive
- TogoMCP, Oxford *Database* journal — schema-injection findings
- [Comunica](https://github.com/comunica) — SPARQL-over-MCP integration
- [NVIDIA/auto-ontology](https://github.com/NVIDIA/auto-ontology) —
  LLM-drafted, expert-certified ontology pipeline
- Palantir OSDK/action-type documentation — public developer docs
- IOF Core (BFO-aligned), NISTIR 8035 (product data sheet ontology),
  ISO 23247 (digital twin framework) — standards references

See also [ontology-engineering-foundations.md](ontology-engineering-foundations.md) for the formal KR/database-theory foundations (existential rules, OBDA, certain answers) and the contested-environment stress test behind these implementation patterns.

## Addendum 2026-12-13: industrial ontology implementations, audited

**IOF-Core reality check.** The Industrial Ontologies Foundry Core - the most serious cross-industry manufacturing ontology effort, NIST-incubated - is deliberately small: 57 terms and 38 relational expressions, "OWL first" with Common Logic underused, positioned as a mid-level hub in a tiered architecture (BFO 2020 top-level, then IOF Core hub, then domain reference ontologies, then application ontologies). Airbus's assembly-system application ontology inherits IOF-Core structure, populates individuals from historical program data, and generalizes reusable classes - feeding a trade-space framework rather than reasoning end-to-end. Even at Airbus scale, formal ontology in practice is a shared semantic backbone plus application-specific extension, not total axiomatization. Practitioners openly document unresolved foundations (temporal representation, entity/relation ambiguity) in the OMG Europe 2025 retrospective. Lesson: build the smallest hub that removes ambiguity, extend per application, and do not attempt complete axiomatization.

**QIF (ISO 23952:2020) precision-schema lessons.** NIST's Quality Information Framework is the reference for measurement-data modeling: (1) a decoupled, normalized relationship model - objects reference each other by id rather than nesting, enabling reuse; (2) four aspects per measured feature - definition, nominal, actual, instance - separating what was specified from what was measured; (3) units as a first-class schema library with SI conversion and significantFigures/decimalPlaces as typed attributes; (4) measurement uncertainty per the GUM as mandatory companion to any conformance decision - a measurement without uncertainty cannot support a pass/fail decision. These four properties are adopted as requirements for any Practicum measurement/evidence schema.

**Open SECS/GEM implementations - existence, not adoption.** bparzella/secsgem is a working Python SECS/GEM library but LGPL-2.1 - license-forbidden as implementation reference under project rules; it remains relevant only as a possible interoperability counterparty. Independent from-scratch simulators exist (E5 binary encoding + E37 HSMS transport + E30 GEM subset in pure-Python asyncio, including a drifting etch-chamber demo), proving the protocol layers are implementable in small code - but these are unvetted individual projects, not authoritative. Conclusion: no reusable open equipment-ontology implementation exists; the schema must be built from standards text and verified secondary descriptions, and a SECS/GEM equipment simulator built in-house as oracle substrate is a legitimate roadmap item rather than wheel-reinvention.

