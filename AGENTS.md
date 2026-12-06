# AGENTS.md — Practicum

## Product boundary

Practicum is a domain-specialized agent environment/verification control plane whose current implementation boundary is **patch generation + offline validation**. The solver is the agent/model attempting the task, not the platform. It is not a production automation agent. Never add autonomous production mutation, cloud apply, cluster apply, CI deployment, or secret handling to the core runtime.

The deterministic mock provider is not a measure of model intelligence. Do not present fixture pass counts as benchmark performance.

## Commands

```bash
python -m pytest                         # test suite
python -m compileall -q src/practicum
python -m practicum demo          # with PYTHONPATH=src when not installed
python -m practicum validate --task fixtures/infra-config/dockerfile-latest-no-user --format json
python -m practicum inspect --task fixtures/infra-config/dockerfile-latest-no-user --role solver --format json
python -m practicum verify --task fixtures/infra-config/dockerfile-latest-no-user --workspace fixtures/infra-config/dockerfile-latest-no-user/input --format json
python -m practicum schema list --format json
python -m practicum run --suite fixtures/infra-config --out .practicum/check
```

After editable installation, use `practicum` instead of `PYTHONPATH=src python -m practicum`.

## Architecture invariants

- Providers receive `SolverTask`, which deliberately excludes verifier expectations.
- Providers return unified diffs; they do not write official output directly.
- Patches apply only below the isolated per-run workspace.
- Independent verifiers decide correctness; solver rationale is never evidence of success.
- Original fixture inputs are hashed before/after and must not change.
- Evidence embeds the task spec and hashes artifacts so replay does not need provider/network/original fixture.
- Local mock/demo/tests must work offline without API keys.
- Solver-role inspection must omit verifier expectations; author/verifier roles may include them.
- JSON-mode stdout is one `practicum.cli-result/v1alpha1` object; do not add human text around it.
- Public schema mirrors under `schemas/` and `src/practicum/schemas/` must stay identical.

## Safety rules for agents

- Do not commit or publish generated `.practicum/` artifacts.
- Do not add secrets, customer data, real infrastructure identifiers, or offensive cyber content.
- Do not weaken verifier, schema, path-safety, or test gates to obtain a green run.
- Contract changes (`task`, statuses, evidence, verifier behavior, replay) require docs and focused tests.
- Use conventional commits in normal development; do not commit directly to protected branches.
