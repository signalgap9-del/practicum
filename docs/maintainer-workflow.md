# Maintainer workflow

This document describes how maintainers should validate changes and prepare the first public release.

## Routine local validation

From a clean checkout:

```bash
python -m venv .venv
# activate the environment for your shell
python -m pip install -e .[dev]
python -m compileall -q src/practicum
python -m pytest
ruff check --no-cache src tests
practicum demo --out .practicum/maintainer-demo
practicum run --suite fixtures/infra-config --out .practicum/maintainer-suite
```

Then replay at least one generated bundle:

```bash
practicum replay .practicum/maintainer-suite/bundles/<bundle-name>
```

Do not commit `.practicum/`, virtual environments, build output, or test caches.

## Review priorities

In descending order:

1. workspace escape, unsafe mutation, or original fixture modification;
2. verifier independence or evidence-integrity regressions;
3. secret/customer-data exposure;
4. schema and replay compatibility;
5. deterministic offline behavior;
6. CLI usability;
7. documentation clarity.

A visually pleasing patch is not sufficient. Review evidence and verifier behavior.

## Contract-change checklist

For task schema, statuses, verifier behavior, evidence shape, replay semantics, provider interface, or CLI behavior:

- [ ] implementation updated;
- [ ] focused tests added or revised;
- [ ] `README.md` updated when user-visible;
- [ ] relevant `docs/` page updated;
- [ ] `CHANGELOG.md` updated;
- [ ] compatibility or migration decision recorded;
- [ ] exact local validation commands and results included in review.

## Fixture review checklist

- [ ] fixture is synthetic and small;
- [ ] broken input is plausible;
- [ ] no real credentials, customer names, production endpoints, or sensitive network data;
- [ ] explanation states scope and non-goals;
- [ ] machine-readable expectations are meaningful rather than brittle formatting assertions;
- [ ] original input remains unchanged after a run;
- [ ] evidence bundle is human-reviewable;
- [ ] replay passes for a solved bundle.

## Whitespace and artifact hygiene

If git is initialized locally, run:

```bash
git diff --check
```

If not using git, inspect for trailing whitespace, missing final newlines, generated caches, and accidental evidence artifacts before publishing. CI should enforce this once repository hosting is available.

## Release preparation checklist

The first public release is not ready until all items below are complete:

- [ ] canonical public repository URL exists;
- [ ] canonical maintainer identities/contact paths replace local scaffold notes;
- [ ] private vulnerability reporting path exists and `SECURITY.md` is updated;
- [ ] code-of-conduct reporting channel exists and `CODE_OF_CONDUCT.md` is updated;
- [ ] CI workflow runs successfully on the hosted repository;
- [ ] full test suite passes on at least one clean hosted runner;
- [ ] `practicum demo`, suite run, and replay pass from an editable install;
- [ ] no generated `.practicum/` artifacts are packaged or committed;
- [ ] license, citation, changelog, roadmap, governance, and security files are reviewed;
- [ ] unsupported claims and placeholder URLs are removed;
- [ ] tag and release notes accurately describe alpha limitations.

## Merge guidance

Prefer small pull requests. Reject or request changes for:

- solver self-certification;
- verifier weakening to make a fixture pass;
- hidden network dependence in offline tests;
- production mutation features;
- unsupported benchmark or production-readiness claims;
- fixture data whose provenance is unclear;
- evidence changes without replay consideration.

## Incident handling for correctness defects

If a released verifier incorrectly marks noncompliant input as solved:

1. reproduce with a minimal fixture;
2. label the affected versions/schemas;
3. fix verifier logic rather than editing old evidence;
4. add regression tests and, when appropriate, replay incompatibility documentation;
5. disclose limitation in changelog/release notes.

Evidence is historical output. It should not be rewritten to make a project look correct.
