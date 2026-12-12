# Semiconductor equipment standards landscape

Verified 2026-12-13 against SEMI published standards listings, Cimetrix/PEER Group (SEMI NA Information & Control Committee co-chair affiliations), and Semiconductor Engineering (2025). This document exists because equipment-domain ontology work must conform to published standards before inventing anything — per the project's standards-first implementation rule. Sources are vendor-neutral standards bodies and committee-affiliated implementers, not marketing material.

## 1. The two-channel architecture (the industry's own separation of concerns)

Semiconductor equipment communication is deliberately split into two independent channels:

- **SECS/GEM — the control channel.** Equipment control, configuration, recipe selection, alarms. Standards: **E4** (SECS-I message transfer), **E5** (SECS-II message content), **E30** (GEM — generic model for communications and control), **E37** (HSMS — high-speed SECS over TCP/IP).
- **EDA / Interface A — the data channel.** High-rate data collection for analysis (FDC, virtual metrology, process engineering). Standards: **E120** (Common Equipment Model), **E125** (Equipment Self Description), **E132** (client authentication/authorization), **E134** (Data Collection Management), **E128** (XML message structures), **E138** (XML common components), **E164** (EDA Common Metadata).

The separation is intentional and architectural: the standards committees designed EDA so that process engineers can change data collection dynamically **without any risk of interfering with equipment control** — "no one wants to accidentally stop the equipment or mess with the recipe selection" (PDF Solutions/Cimetrix, committee co-chair). EDA does not replace SECS/GEM; it runs alongside it. This is the industry's own version of the read/write separation that operational ontologies need: monitoring must never be able to mutate.

## 2. E120 CEM — the industry's built-in equipment ontology

The Common Equipment Model defines the standard object hierarchy of semiconductor equipment: equipment → modules → sub-modules, with named parameters, events, and state machines. This is, in effect, a published ontology scaffold for equipment — object types and their containment/relations are already standardized rather than invented. Any equipment domain pack should implement E120-compatible object types first and extend only where the standard is silent.

## 3. E125 EqSD — machine-readable self-description

Equipment Self Description requires equipment to describe its own data model in machine-readable form: what parameters exist, their types, units, and structure. A client can ask the equipment what it is before subscribing to anything. This is a published-standard version of exactly what an agent-facing schema needs — and proof that the industry independently converged on schema-first interfaces two decades ago.

## 4. E164 — common metadata vocabulary

E164 standardizes the metadata layer across EDA implementations so that collected data carries uniform semantics across equipment vendors. Combined with E134 (which manages data collection plans — what to collect, at what rate, filtered how), this is the standards-defined substrate for any equipment analytics or agent system.

## 5. GEM300 — 300mm wafer logistics vocabulary

For 300mm fabs: **E39/E40** (process jobs), **E87** (carrier management), **E90** (substrate tracking), **E94** (control jobs), **E116** (equipment performance tracking), **E157** (module process tracking). These define the job/wafer/carrier state machines that any equipment-operations ontology must respect.

## 6. Metrics standards — E10 and E79

- **E10**: reliability, availability, maintainability (RAM) — standardized definitions of equipment states (productive, standby, engineering, scheduled/unscheduled downtime, non-scheduled) and the time-based state model.
- **E79**: OEE — standardized overall equipment effectiveness computation.

These matter for ontology design because they standardize **what the states and metrics are**, not just the data format. An equipment ontology that uses non-E10 state definitions is non-standard by construction.

## 7. ISA-95 positioning — correction of a prior loose claim

ISA-95 is the generic manufacturing enterprise-control integration standard (ERP↔MES levels, B2MML). It is **not** the semiconductor equipment standard. Semiconductor manufacturing replaces the equipment-interaction levels with the SEMI suite above. The correct layering for this industry: SEMI standards at equipment level; ISA-95 concepts apply, if at all, only at the MES/ERP integration boundary. Earlier informal claims conflating "ISA-95/SEMI" as a unit should be read with this correction.

## 8. Precision as a schema property — what this industry adds to the ontology requirements

Semiconductor manufacturing is a precision-critical domain: process windows are narrow, measurement uncertainty is comparable to tolerances, and data without context is noise. Consequences for ontology design, beyond what generic industrial ontology requires:

1. **Units, sampling rate, and calibration lineage are first-class properties** of every measurement object — not optional metadata.
2. **Context binding is mandatory**: a sensor value means nothing without chamber/module identity (E120 path), wafer/lot context (E90/E40), recipe and step index, and timestamp in valid time. The schema must make uncontextualized data unrepresentable.
3. **Measurement uncertainty is typed**, following the same principle as the defense-grade confidence grading documented in [ontology-engineering-foundations.md](ontology-engineering-foundations.md) — here driven by metrology precision rather than adversarial contamination.

## 9. Consequences for Practicum

- The equipment domain pack's object model should implement an **E120/E164-compatible slice** (equipment/module/submodule hierarchy, typed parameters with units, standard state model per E10) rather than an invented schema. Extensions only where standards are silent.
- The two-channel separation is adopted as an architectural invariant for any equipment-facing design: **data collection and control are separate interfaces with separate permissions**, and the agent's default channel is read-only data — control actions, if ever in scope, are separate validated action types.
- The legacy transport (SOAP/XML web services) is dated, but the information models are the standard. Practicum models the information model, not the transport.

## Boundaries

- SEMI standards documents are paywalled; this document reflects verified public descriptions from SEMI, committee-affiliated implementers (Cimetrix/PDF Solutions, PEER Group), and Semiconductor Engineering. Exact clause-level conformance requires the standards documents themselves.
- This document is a standards map, not a conformance claim. No part of Practicum currently implements SECS/GEM or EDA.
