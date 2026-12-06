# Security Policy

## Scope

Practicum handles untrusted solver proposals and infrastructure configuration text. Security-relevant defects include, but are not limited to:

- patch path traversal or symlink escape from the isolated workspace;
- evidence that silently omits solver actions or verifier failures;
- secret leakage into artifacts, logs, prompts, or provider metadata;
- replay accepting tampered final artifacts as authentic;
- provider adapters exposing credentials or invoking undeclared network endpoints;
- any feature that crosses the documented boundary into autonomous production mutation.

## Supported versions

The project is pre-release alpha software. Only the current `0.1.x` line is considered for fixes. No long-term support commitment exists yet.

## Reporting a vulnerability

Do **not** open a public issue for a vulnerability. Until the first public project home is established, contact a maintainer listed in `MAINTAINERS.md` through a private out-of-band channel. Once the repository is public, GitHub private vulnerability reporting should be enabled and this file updated with the canonical reporting path.

Please include:

- affected version or commit;
- minimal reproduction steps;
- expected and actual behavior;
- whether fixture inputs, evidence, patches, or provider traffic are affected;
- any suggested mitigation.

Do not include real credentials, customer data, or production configuration in a report. Redact secrets before sending artifacts.

## Response expectations

This is currently a small volunteer-maintained project. Maintainers aim to acknowledge actionable reports within 7 days and to prioritize workspace escape, credential leakage, and evidence-integrity issues. No service-level guarantee is implied.

## Security model summary

- Inputs are copied to an isolated working directory before solving.
- Unified diffs are constrained to workspace-relative UTF-8 file paths.
- Absolute paths, parent traversal, backslash ambiguity, Windows device/ADS/non-portable path components, symlinks, binary patches, oversized patches, and multi-entry duplicate file patches are rejected.
- The original fixture input is hashed before and after a run; unexpected mutation is a hard error.
- The local mock runtime performs no network access and requires no API key.
- The in-process provider API is not a sandbox. Do not run untrusted provider code with access to secrets or production credentials.

See `docs/security-model.md` for details and limitations.
