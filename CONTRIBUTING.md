# Contributing

Thank you for helping build Practicum. The project is an alpha-quality solver-building harness, so correctness of contracts matters more than feature count.

## Development setup

```bash
python -m venv .venv
# PowerShell: .venv\Scripts\Activate.ps1
# Git Bash:   source .venv/Scripts/activate
# Unix:       source .venv/bin/activate
python -m pip install -e .[dev]
python -m pytest
ruff check --no-cache src tests
python -m compileall -q src/practicum
practicum demo --out .practicum/check-demo
```

The mock provider, fixture suite, tests, and replay paths must work offline without API keys.

## Required change discipline

- Keep runtime dependencies minimal and justified.
- Do not weaken tests, verifier checks, path safety, or schema validation to make a change pass.
- Do not add secrets, customer data, proprietary code, benchmark hype, or unsupported performance claims.
- Do not introduce autonomous production mutation. The product boundary is patch generation plus offline validation.
- Use Conventional Commits when contributing through version control.
- Open a pull request rather than committing directly to a protected branch.

A change is complete when:

1. tests pass locally;
2. the user-visible path affected by the change is verified;
3. documentation is updated for contract, CLI, schema, or behavior changes;
4. generated `.practicum/` output is not included in the patch.

## Contract-sensitive areas

Please treat these files as compatibility surfaces:

- `src/practicum/task.py` — task schema;
- `src/practicum/models.py` — statuses and result shapes;
- `src/practicum/verifiers/` — independent oracle behavior;
- `src/practicum/evidence.py` and runner evidence construction — replay compatibility;
- `src/practicum/patch.py` — workspace safety.

Changes there should include focused tests and, when appropriate, an addition to `docs/` or `CHANGELOG.md`.

## Fixture contributions

New infrastructure repair fixtures must be small, realistic, non-customer-derived, and offline-validatable. Every fixture needs:

- broken input below `input/`;
- `task.yaml` with a provider-visible goal and independent verifier expectations;
- `explanation.md` describing the misconfiguration and repair intent;
- no secrets, real customer identifiers, or offensive security content.

A deterministic mock repair is welcome for regression coverage, but fixtures should not exist merely to make the mock look capable. Interesting fixtures expose relational constraints, verifier failure modes, repair iteration, or evidence quality.

## Reporting security issues

Do not open public issues for vulnerabilities. Follow `SECURITY.md`.
