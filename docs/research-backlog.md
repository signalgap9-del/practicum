# Research backlog — verified-evidence checklist

Working contract: every item ends with verified primary sources (DOI-resolved, author-vetted) written into the relevant docs. No implementation from memory. Status: `[ ]` open, `[~]` partial, `[x]` done.

## A. Semiconductor equipment data modeling (highest priority)

- [x] A1. SEMI standards map verified — SECS/GEM vs EDA two-channel, E120/E125/E164, ISA-95 correction → `docs/semiconductor-equipment-standards.md`
- [x] A2. E120 CEM object hierarchy in detail — equipment/module/submodule types, parameters, events, state machines. Sources: SEMI E120 spec (paywall — check library/patent citations for structure), Cimetrix EDA documentation series, PEER Group technical papers
- [x] A3. Patents on equipment data models and process control — target assignees: Applied Materials, Lam Research, KLA, ASML, Tokyo Electron. Search: Google Patents for "equipment data acquisition", "fault detection classification semiconductor", "run-to-run control" — patents reveal production architecture papers don't
- [x] A4. FDC/VM production papers — multivariate SPC in fabs (Hotelling T², PCA/SPE implementations), virtual metrology accuracy studies. Vet authors: university fabs-imbedded groups (e.g., UC Berkeley, UT Austin), PDF Solutions, Lam/Applied/KLA research arms
- [x] A5. Wet process/cleaning equipment specifics — the mid-tier Korean maker domain: what data these tools emit, what failure modes matter, published process-control research for cleaning/coat-develop tracks
- [x] A6. Chamber matching / tool-to-tool variation literature — statistical methods used in production

Completed in this pass: A3–A6 (patents, FDC/VM, wet process, chamber matching), B2 (OPC UA), C1–C3 (optimization/simulator/RL evidence) — all consolidated in `docs/semiconductor-equipment-ai-evidence.md`. C1 folded into the wet-process/optimization evidence there.

## B. Ontology and data modeling depth

- [x] B1. IOF-Core / BFO usage in manufacturing — Airbus OntoCommons case depth check: what they axiomatized vs what stayed informal
- [x] B2. OPC UA companion specifications vs SEMI overlap — what equipment makers actually deploy
- [x] B3. QIF (Quality Information Framework) deep read — NIST measurement/quality data model; precision-schema design reference
- [x] B4. Existing equipment-ontology open implementations audit — anything reuse-able before writing our own schema

## C. Process/manufacturing methods research (papers + patents)

- [x] C1. Recipe optimization production evidence beyond AppliedPRO — additional verified cases with numbers
- [x] C2. Surrogate/digital-twin of process chambers — published validated simulators usable as oracle substrates (license-checked)
- [x] C3. RL in production control — honest inventory of what has actually shipped vs simulation-only claims
- [x] C4. Manufacturing-methods patents in cleaning/wet process — how process knowledge is encoded in patents (recipes, parameter windows, constraints)

## D. Architecture implementation prep

- [ ] D1. Ontop + Graal hands-on read — APIs, mapping formats (R2RML), what their correctness evidence looks like
- [ ] D2. pySHACL validation semantics — closed-world nuances, performance characteristics
- [ ] D3. Palantir OSDK generated-client pattern — how per-ontology typed interfaces are generated, applicable design
- [x] D4. P0–P3 implementation inventory into ROADMAP.md as committed milestones

## E. Currency maintenance

- [ ] E1. Monthly re-verification pass: frontier model/agent benchmark shifts, new scientific-agent benchmarks, SEMI standards revisions — date-stamped updates only
## F. Lithography/metrology inverse-problems depth (identified gap, 2026-12-13)

Coverage hole found on audit: prior passes covered process equipment/etch/clean but NOT the lithography-metrology inverse-problems literature where ASML-grade research lives. Known structure now mapped:

- ASML research publishes mainly in SPIE proceedings, not journals — different venue than searched so far
- Inverse electromagnetics for EUV mask metrology: TU Delft Optics group with ASML as industrial partner (scatterometry inverse reconstruction, ptychography phase retrieval) — literally inverse problems as the industrial workhorse
- ASML holistic lithography loop: scanner model + computational lithography + YieldStar scatterometry calibration, closing the loop on wafer data (SPIE 10.1117/12.898955, 10.1117/12.918028, 10.1117/12.917516)
- Industry-academia structure: imec-ASML joint labs (Advanced Patterning Center, high-NA EUV lab, ~30yr collaboration); Albany NanoTech with IBM/AMAT/TEL/ASML/Lam as on-site partners; IBM+Applied+CNSE virtual-laboratory process modeling program
- imec scale: 5,500 researchers, $5B+ pilot line — the ecosystem where equipment research actually happens

- [ ] F1. SPIE computational lithography survey — SMO/ILT inverse problem formulations, what math ASML-grade teams actually use
- [ ] F2. Scatterometry inverse reconstruction — regression schemes, sensitivity analysis, phase retrieval literature (TU Delft optics group lineage)
- [ ] F3. Model calibration loop architecture — how YieldStar-style metrology closes the loop with scanner/computational-litho models (the calibration-feedback pattern relevant to oracle design)

