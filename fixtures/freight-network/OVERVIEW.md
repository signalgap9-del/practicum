# freight-network domain pack

A tiny, honest reimplementation of the operational-ontology pattern that
Palantir Foundry industrialized — objects, links, **actions with validation**,
and agent access over MCP — applied to a freight/logistics domain with fully
synthetic data.

## Why this exists

Airbus runs on this pattern (Skywise, built on Foundry: A350 delivery
accelerated 33% after integrating 5M-part production data into one ontology).
Flow Engineering builds requirement-consistency agents on the same shape.
The pattern is worth billions — but the public world mostly *talks* about
ontologies. This repo is the smallest version that actually *runs*:

```
schema (Turtle) → SHACL shapes (the oracle) → synthetic instance graph
→ SPARQL endpoint → MCP server → agent benchmark (natural language → SPARQL)
```

No customer data, no confidential anything — freight is deliberately chosen
because every invariant is crisp and synthesizable.

## The verification thesis

Generation and validation live in separate failure modes. The LLM proposes;
the ontology stack disposes. OWL reasoners handle schema hygiene, but OWL's
open-world assumption cannot enforce completeness — so **SHACL shapes are the
oracle layer**: "every shipment has exactly one current location", "vehicle
capacity is never negative", "hazmat shipments never route through passenger
terminals". The agent cannot edit the shapes. That separation is the product.

## Roadmap

- [x] `schema/freight.ttl` — core freight ontology slice (v0.1)
- [ ] `shapes/` — SHACL constraint shapes (the oracle)
- [ ] `gen/` — synthetic instance-graph generator (fleets, routes, shipments)
- [ ] `server/` — SPARQL endpoint + MCP server with schema-context injection
      (two-stage: entity resolution → schema-guided query generation, per
      TogoMCP's published findings)
- [ ] `actions/` — action types with preconditions (Palantir-style kinetics):
      assign-shipment, reroute, consolidate — validated before commit
- [ ] `bench/` — 50 natural-language questions, exactness scoring, baseline
      vs schema-injected comparison

## References

- Palantir Foundry Ontology docs (objects/links/actions/actionLevelValidation)
- Airbus Skywise ontology (Palantir impact case, PHM Society paper)
- TogoMCP, Oxford *Database* — schema injection beats orchestration
- NIST OntoSTEP/STP2OWL, IOF Core, ISA-95 — manufacturing ontology lineage
- W3C SHACL (2017) — closed-world validation for RDF graphs
