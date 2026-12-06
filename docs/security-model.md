# Security model

Practicum is designed around constrained offline repair. The most important security fact is also the simplest: **the core runtime never applies configuration to production systems.**

## Security boundary

In scope for v0.1 protection:

- fixture input copying;
- unified-diff parsing and application;
- workspace path confinement;
- original fixture immutability checks;
- artifact integrity and replay;
- redaction of common secret-like provider metadata keys;
- explicit, non-default network configuration for the experimental provider adapter.

Out of scope for v0.1 protection:

- sandboxing malicious in-process Python provider code;
- protecting a machine that already has hostile code execution;
- validating real cloud/cluster/security outcomes beyond declared offline checks;
- secret detection in arbitrary fixture content;
- cryptographic signing or provenance verification of evidence;
- protection against malicious external tools, because external tools are not executed.

## Trust boundaries

### Task fixture boundary

Fixtures are input data but may still be hostile or malformed. Loader validation rejects path traversal, symlinks, missing input files, invalid schema versions, duplicate expectation IDs, and unsupported kinds. Fixture content itself is never executed.

A fixture can contain arbitrary configuration text, including insecure examples, because repair tasks often need insecure starting states. Fixture examples must be synthetic and must not include real secrets or customer data.

### Provider boundary

Providers are currently Python objects running in the same process. This is a composition boundary, not a security sandbox. The contract prevents well-behaved providers from writing official output directly or receiving verifier expectations through the runner. It cannot prevent malicious Python code from importing modules, reading files, or using the network.

Do not run untrusted provider implementations on machines with secrets or production credentials. Process/container isolation is roadmap work.

### Patch boundary

The patch applier is a security-sensitive control. It rejects:

- absolute paths, drive-qualified paths, and parent traversal;
- backslash path ambiguity, Windows device names, alternate-data-stream colons, and non-portable wildcard/control characters;
- symlinks in existing target paths;
- binary patches, renames, mode changes, quoted exotic paths;
- duplicate file entries;
- patches over 1 MiB or touching more than 100 files.

All file entries are parsed and simulated before writes begin. This prevents ordinary malformed multi-file patches from creating partially applied candidates. It is not a complete transactional filesystem guarantee against crashes or operating-system write failures.

### Verifier boundary

Verifiers read but do not mutate the candidate workspace. Verification may parse YAML, Dockerfile instructions, or a small HCL subset. It does not evaluate embedded scripts, execute hooks, contact Kubernetes, run Terraform/OpenTofu, or invoke cloud APIs.

### Evidence boundary

Evidence is detailed operational data. It may contain fixture contents indirectly through patches and artifact files. Do not run the harness on secret-laden configuration unless you are authorized to store that information in the output directory. Metadata redaction is not a substitute for data governance.

Evidence hashes are integrity checks against accidental or post hoc file modification in a bundle. They are not signatures and do not establish who produced the evidence.

## Network and credential policy

- The deterministic mock provider performs no network access.
- Tests, fixtures, demo, and replay do not require network access or API keys.
- The OpenAI-compatible adapter has no default endpoint. A caller must explicitly provide base URL and model.
- The adapter rejects embedded credentials in the base URL.
- API keys are read only from a caller-named environment variable and are not intentionally written to evidence.
- Provider endpoints are not written to evidence; only `endpoint_configured` and redaction metadata are recorded.

Despite these controls, a model prompt necessarily includes task file contents when using an external/local model provider. Do not send secret or customer configuration to a provider endpoint unless that deployment is authorized for the data.

## Filesystem behavior

For every run:

1. original `input/` is hashed;
2. files are copied into the run's `workspace/`;
3. solver patches can affect only that workspace;
4. original input is hashed again after the run;
5. mismatch causes a hard error rather than quietly writing evidence.

Copying uses regular files only. Symlinked input files are rejected during loading or scanning.

## Replay threats

Replay defends against simple artifact tampering by checking declared hashes and recomputing input file-set hash. It does not use the original fixture. However, an attacker who can rewrite both artifact files and `evidence.json` can produce a consistent-looking fake bundle because evidence is unsigned. Treat unsigned evidence as audit evidence only within a trust domain. Signing/provenance is future work.

## Operational misuse risks

Even a technically correct patch can be harmful if the declared goal is wrong. Examples:

- restricting access to the wrong CIDR;
- pinning a vulnerable image version;
- adding security controls to one container but missing a second workload;
- treating offline validation as proof of production safety.

Human review remains necessary for high-impact infrastructure. Practicum output should be evidence for review, not an autonomous deployment decision.

## Secure usage recommendations

- Run in a least-privilege local account.
- Keep output directories access-controlled when fixture content is sensitive.
- Use synthetic/redacted fixtures whenever possible.
- Do not configure external provider access for sensitive data without a data-use review.
- Treat the mock as a test harness component, not a security decision engine.
- Preserve the boundary: review patches before applying them with separate, explicitly user-controlled infrastructure tooling.

## Pre-public-release security work

Required before first public release:

- canonical private vulnerability reporting channel;
- canonical public maintainer identities/contact metadata;
- CI execution of the full offline suite;
- review that no fixture or documentation contains real credentials or customer references.

Recommended soon after:

- golden replay bundles;
- provider process isolation;
- network-disabled test enforcement;
- evidence signing design.
