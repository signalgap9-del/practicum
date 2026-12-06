# Governance

## Project purpose

Practicum exists to build trustworthy solver loops for applied AI engineering problems: solvers propose, independent tools decide, and durable evidence travels with the result. Governance decisions should protect that purpose and the strict non-production-mutation boundary.

## Current stage

The project is in an initial maintainer-led stage. It is intentionally lightweight until there is a public repository, multiple active maintainers, and external adopters.

## Roles

- **Maintainers** review changes, merge or reject contributions, cut releases, own security triage, and protect project boundaries.
- **Contributors** submit issues, documentation, fixtures, tests, and code.
- **Solver-pack authors** maintain domain fixtures and verifiers but do not control core status or evidence semantics unless they are also core maintainers.

## Decision making

1. Small, clearly scoped changes may be approved by one maintainer.
2. Contract changes require explicit maintainer review and documentation. Contract changes include task schema, statuses, verifier semantics, evidence schema, replay compatibility, security boundaries, and CLI behavior.
3. Controversial or architectural decisions should first be written as a short design note in an issue or pull request. The preferred decision rule is lazy consensus among active maintainers.
4. If consensus cannot be reached, the initial maintainer makes the decision and records the rationale. This tie-breaker exists to avoid governance vacuum during the alpha stage, not to bypass review.

## Maintainer additions and removal

A maintainer may be added after sustained high-quality contributions, demonstrated contract care, and agreement from existing maintainers. A maintainer may be removed for misconduct, security negligence, prolonged inactivity, or loss of trust. Removal rationale should be recorded privately where sensitive and summarized publicly where appropriate.

## Releases

Releases must be reproducible from a tagged source tree, include a changelog entry, pass the full test suite, and avoid generated evidence artifacts. Version numbers use semantic versioning intent, but compatibility guarantees remain limited before 1.0.

## Boundary commitment

No governance process may approve a feature whose primary purpose is autonomous production mutation. Deployment, apply, rollback, or cloud/cluster mutation integrations are outside the core solver boundary unless a future documented design explicitly separates them into user-controlled tooling with independent review.
