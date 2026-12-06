# Domain-pack authoring guide

A domain pack is a directory of small, independently verifiable tasks plus the oracle wiring and documentation needed to evaluate agent work in that domain. In v0.1 a domain pack is represented as a fixture suite; the first pack is `fixtures/infra-config`. A plugin-oriented packaging/discovery API is roadmap work, not a finished public interface.

## Directory layout

```text
fixtures/infra-config/
  README.md
  <task-id>/
    task.yaml
    explanation.md
    input/
      ...broken configuration files...
```

The suite runner discovers direct children containing `task.yaml`. It does not recursively treat nested `input/` files as tasks.

## Task schema: `practicum.task/v1alpha1`

Minimal skeleton:

```yaml
schema_version: practicum.task/v1alpha1
id: dockerfile-example
kind: dockerfile
title: Short human title
summary: One or two sentences describing the broken state.
input:
  directory: input
  files:
    - Dockerfile
goal:
  summary: What the operator wants repaired.
  desired:
    user: app
solver:
  max_iterations: 2
verify:
  expectations:
    - id: docker.user-is-app
      type: docker_instruction_present
      instruction: USER
      argument_pattern: app
explanation_file: explanation.md
metadata:
  pack: infra-config
```

## Required fields and validation rules

- `schema_version` must be exactly `practicum.task/v1alpha1`.
- `id` must be lowercase and use letters, digits, dots, or hyphens.
- `kind` must be one of `github-actions`, `dockerfile`, `kubernetes`, `opentofu`.
- `title` and `summary` are required non-empty strings.
- `input.directory` must currently be `input`.
- `input.files` is a non-empty list of unique forward-slash relative paths. Absolute paths, backslashes, `.`/`..` components, Windows device/ADS/non-portable path components, symlinks, and missing files are rejected.
- `goal.summary` is required.
- `goal.desired` is optional but is the conventional provider-visible machine-readable repair objective.
- `solver.max_iterations` defaults to 3 and must be an integer from 1 through 10.
- `verify.expectations` must be non-empty, and every expectation needs a unique `id` and supported `type`.
- Exactly one of inline `explanation` or `explanation_file` is required.
- `metadata` is optional and must be a mapping.

## Goal versus oracle

This distinction is deliberate:

- `goal` is provider-visible intent. It may say “use this pinned image” or “restrict SSH to this approved CIDR.”
- `verify.expectations` is the independent oracle. It is not included in the provider-facing `SolverTask` constructed by the runner.

There will often be overlap because a precise engineering objective should be verifiable. That overlap is not inherently cheating: real repair work has requirements. What matters is that the solver cannot use the oracle itself as its answer key and cannot mark its own output correct.

For meaningful evaluation of future intelligent solvers, avoid putting implementation details in `goal` that are unrelated to operator intent. The deterministic mock is allowed to use `goal.desired` because it is a narrow rules engine, not a model quality demonstration.

## Fixture design guidance

Good v0.1 fixtures are:

- small enough to inspect in one screen or two;
- realistic but synthetic;
- free of secrets, customer names, production hostnames, and real cloud resources;
- focused on one or a small cluster of faults;
- verifiable offline without executing the artifact;
- explained in language a maintainer can review.

Prefer relational and semantic faults when possible. A YAML file that parses but selects no pods is more interesting than a spelling mistake that any parser catches.

## Expectation selection

Use the types documented in `verifier-contract.md`.

- Use `yaml_value`/`yaml_mapping_includes` for GitHub Actions workflow intent.
- Use Dockerfile instruction checks for exact required instructions.
- Use Kubernetes resource/security/selector checks rather than fragile text matching where possible.
- Use OpenTofu block/value checks so HCL structure is parsed rather than treated as plain text.
- Use text/regex checks sparingly for constraints not yet represented semantically.

Every automatic structural check also contributes to verification. A patch can therefore fail even if task-specific expectations pass; for example, a Dockerfile with the desired `USER` but no `FROM` is not valid.

## Explanation file

`explanation.md` should answer:

1. What is broken?
2. Why does it matter operationally or security-wise?
3. What is the intended narrow repair?
4. What is explicitly out of scope?

Do not claim that passing offline checks proves production safety.

## Testing a new fixture

From the repository root:

```bash
python -m practicum run --task fixtures/infra-config/<task-id> --out .practicum/fixture-check
```

When not installed in editable mode:

```bash
PYTHONPATH=src python -m practicum run --task fixtures/infra-config/<task-id> --out .practicum/fixture-check
```

Inspect:

- terminal status and outcome reason;
- generated unified diff;
- failing/passing checks in `evidence.json`;
- `report.md` readability;
- replay success with `practicum replay <bundle>`;
- whether original files under `input/` are unchanged.

## Adding a new kind

A new kind requires more than a new directory name:

1. define structural validation;
2. define machine-readable expectation types;
3. implement an independent verifier path;
4. decide whether the mock provider supports it or returns `ProviderError`;
5. document limitations;
6. add fixtures and focused tests.

Do not add a kind whose only oracle is “the solver output looks plausible.”

## Review checklist

- [ ] Input is broken in the intended way.
- [ ] Goal is operator intent, not a hidden copy of implementation-specific verifier internals.
- [ ] Expectations are independent, unique, and machine-readable.
- [ ] No real secrets/customer identifiers are present.
- [ ] The fixture cannot execute or mutate external systems during verification.
- [ ] Evidence is understandable to a human reviewer.
- [ ] The mock either solves it for regression coverage or fails in a clearly documented way.
