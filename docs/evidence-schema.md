# Evidence schema

Evidence bundles are the durable output of a run. `evidence.json` is the machine-readable source of truth; `report.md` is a rendering and must not be treated as authoritative.

Current schema version: `practicum.evidence/v1alpha1`.

A generated formal JSON Schema is a v0.2 roadmap item. This document is the v0.1 contract reference.

## Bundle layout

```text
<bundle>/
  evidence.json
  report.md
  workspace/                    isolated working copy used during the run
  artifacts/
    input/...                   byte-preserving copy of original input tree
    final/...                   final candidate tree
    iterations/
      001.patch                 provider proposal for iteration 1
      ...
```

`workspace/` is retained for debugging but is not part of the hashed portable artifact manifest. Replay uses `artifacts/final` and the embedded task specification.

## Top-level object

Required top-level keys:

| Key | Type | Meaning |
|---|---|---|
| `schema_version` | string | exactly `practicum.evidence/v1alpha1` |
| `bundle_id` | string | run directory name, unique for the local output root |
| `created_at` | string | UTC ISO-8601 creation time |
| `task` | object | task identity and embedded complete task specification |
| `input` | object | input file-set hash, source immutability check, file manifest |
| `solver` | object | provider and boundary metadata |
| `iterations` | array | per-iteration proposal/apply/verification records |
| `verification` | object or null | final independent verification result, or null when no candidate existed |
| `outcome` | object | terminal status, reason, changed files, final file-set hash |
| `artifacts` | array | hashed portable artifact manifest |
| `environment` | object | non-secret Python/platform facts |
| `cost` | object | null-preserving cost placeholder model |
| `timing` | object | wall-clock diagnostic timing |
| `replay` | object | bundle portability metadata |

## Input hashing

`input.manifest` entries contain:

```json
{"path": "Dockerfile", "sha256": "...", "size_bytes": 123}
```

Paths are sorted forward-slash relative paths. The v0.1 file-set hash is computed by updating SHA-256 for each sorted entry with:

```text
UTF-8(path) || NUL || decimal size || NUL || raw bytes of that file's SHA-256 digest
```

This binds path, size, and content digest without filesystem timestamps or platform-specific metadata. It is a content-addressing convenience, not a signature. Evidence is not yet cryptographically signed.

`input.source_sha256_after` is computed from the original fixture after the run. `input.source_unchanged` must be true. A mismatch is a hard runner error and evidence is not written as a trustworthy result.

## Iteration object

Each iteration contains:

| Key | Meaning |
|---|---|
| `iteration` | one-based iteration number |
| `duration_ms` | wall-clock iteration duration |
| `proposal` | provider name/model, rationale, cost if any, redacted metadata; null when no proposal was produced |
| `proposal_error` | provider failure text, if any |
| `patch_sha256` | SHA-256 of exact unified diff bytes as UTF-8 |
| `patch_artifact` | bundle-relative patch path such as `artifacts/iterations/001.patch` |
| `patch_unified_diff` | exact patch text embedded for portability and report rendering |
| `apply_status` | `applied`, `rejected`, `error`, or `not_attempted` |
| `apply_error` | patch syntax/apply/safety failure text, if any |
| `changed_files` | paths affected by that patch according to the patch applier |
| `verification` | independent verification result after the iteration, or null |

Provider metadata keys containing token/secret/password/api-key-like names are redacted before evidence is written. Redaction is a safeguard, not permission to include sensitive values in prompts or files.

## Verification object

```json
{
  "verifier": "infra-config-verifier/v0.1",
  "passed": true,
  "completed": true,
  "error": null,
  "score": 1.0,
  "passed_checks": 10,
  "failed_checks": 0,
  "required_checks": 10,
  "checks": [
    {
      "id": "structure.dockerfile.parse",
      "passed": true,
      "message": "Dockerfile instructions parsed",
      "severity": "error",
      "evidence": {"file": "Dockerfile", "errors": []}
    }
  ]
}
```

`score` is passed required checks divided by total required checks. It is diagnostic detail, not a benchmark metric.

## Outcome object

```json
{
  "status": "solved",
  "reason": "all applicable verifier checks passed",
  "iterations_used": 1,
  "changed_files": ["Dockerfile"],
  "final_fileset_sha256": "..."
}
```

Status semantics are contractual and documented in `README.md` and `docs/architecture.md`. Consumers must not infer additional meaning from pass counts; in particular, fixture results are not model benchmark scores.

## Cost object

```json
{
  "model": "placeholder/v1",
  "currency": "USD",
  "total_usd": 0.0,
  "input_tokens": null,
  "output_tokens": null,
  "provider": "mock-rulebased/v0.1",
  "pricing_version": null,
  "note": "..."
}
```

`total_usd` is `0.0` for the local mock and null when a provider does not report complete cost. Practicum does not invent vendor prices in v0.1. Token fields are null unless a future schema wires real provider usage into the cost model.

## Artifact manifest

Every file under `artifacts/` is listed with bundle-relative path, SHA-256, and size. This includes input copies, final files, and iteration patches. It does not include `evidence.json`, `report.md`, or the debug `workspace/` copy.

Replay recomputes these hashes and requires an exact regular-file set. Missing files, undeclared extra files, duplicate manifest entries, symlink substitution, size mismatch, or hash mismatch fails replay integrity.

## Environment object

The object records Python version/implementation, platform system/release, OS name, and Practicum version. It deliberately excludes hostname, username, environment variables, and working-directory secrets.

## Replay schema

Replay writes `practicum.replay/v1alpha1` with:

- artifact integrity result;
- recomputed input hash result;
- independent verification completion result;
- re-derived status and consistency with the original outcome;
- full verification detail;
- explicit `solver_invoked: false` and `provider_invoked: false`.

A replay pass means the bundle is internally intact and re-verifies to the same status under the current verifier implementation. It does not prove original production impact or future verifier compatibility.

## Compatibility guidance

Before changing evidence shape:

1. decide whether old bundles can still replay;
2. increment the schema version for incompatible changes;
3. document migration behavior;
4. add golden bundle tests;
5. update this file, `README.md`, and `CHANGELOG.md`.
