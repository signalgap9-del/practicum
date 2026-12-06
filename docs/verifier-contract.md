# Verifier contract

A verifier is the correctness oracle. It is not a solver tool, a reward function controlled by the solver, or a decorative post-processor.

## Interface

```python
class Verifier(Protocol):
    name: str

    def verify(self, task: TaskSpec, workspace: Path) -> VerificationResult:
        ...
```

Required behavior:

- inspect the workspace read-only;
- use the complete `TaskSpec`, including verifier expectations;
- return typed `CheckResult` evidence;
- never invoke or consult the solver;
- never mutate the workspace;
- treat parseable-but-noncompliant files as failed checks, not verifier crashes;
- reserve incomplete verification for actual verifier/configuration/internal errors.

## Result semantics

`VerificationResult.completed=True` means the verifier produced a complete judgement. Every check has severity `error` in the current infrastructure verifier.

- `passed=True`: every required check passed.
- `passed=False` with `passed_count > 0`: partial constraint satisfaction.
- `passed=False` with `passed_count == 0`: no correctness credit.
- `completed=False`: the verifier itself could not produce a trustworthy judgement.

The runner maps these to terminal statuses as documented in `architecture.md`. A verifier must not return self-congratulatory solver metadata as check evidence.

## CheckResult requirements

Each check has:

- stable `check_id`;
- boolean `passed`;
- human-readable `message`;
- severity (`error` or `warning`);
- structured `evidence` mapping.

Check IDs should remain stable across patch iterations so repair feedback can be compared. Evidence should include relevant paths and observed values while avoiding secrets.

## Built-in structural validation

### GitHub Actions

Structural checks cover:

- safe YAML parsing using YAML 1.2-style booleans, so the literal key `on` remains `on`;
- mapping root;
- required top-level `name`, `on`, and `jobs`;
- non-empty jobs mapping;
- job `runs-on` and non-empty mapping-valued `steps`.

This is shape validation, not execution of a workflow and not full GitHub schema validation.

### Dockerfile

Structural and lint checks cover:

- instruction parsing with simple line continuations;
- first instruction is `FROM`;
- `CMD` or `ENTRYPOINT` exists;
- no implicit or explicit `latest` base image;
- no `ADD` instruction;
- final `USER` is present and not root/UID 0.

These are intentionally opinionated basic repair-pack constraints. They are not a complete replacement for Docker BuildKit or policy-as-code tooling.

### Kubernetes

Structural checks cover:

- multi-document safe YAML parsing;
- at least one document;
- `apiVersion`, `kind`, and `metadata.name` on every object;
- workload containers/initContainers have `name` and `image`.

No cluster is contacted. No CRD or Kubernetes schema validation is performed in v0.1.

### OpenTofu/Terraform

Structural validation uses a deliberately small offline HCL subset parser supporting:

- nested blocks and labels;
- attributes with strings, numbers, booleans, null, lists, objects;
- comments and simple references such as `var.name`.

Unsupported features include function calls, conditionals, heredocs, dynamic blocks, and the full HCL expression language. The verifier rejects unsupported syntax loudly as a parse failure rather than guessing.

## Machine-readable expectation types

### Generic text checks

| Type | Required fields | Meaning |
|---|---|---|
| `text_contains` | `file`, `value` | file text contains exact substring |
| `text_not_contains` | `file`, `value` | file text does not contain exact substring |
| `regex` | `file`, `pattern` | multiline regex search matches |
| `regex_absent` | `file`, `pattern` | multiline regex search does not match |

### Generic single-document YAML checks

| Type | Required fields | Meaning |
|---|---|---|
| `yaml_value` | `file`, `path` plus `equals`/`pattern` or neither | path exists, equals a strict value, or string fully matches pattern |
| `yaml_mapping_includes` | `file`, `path`, `entries` | mapping at path includes each key/value exactly |

Strict equality is type-sensitive: boolean `true` is not integer `1`, and lists/mappings compare recursively.

### Dockerfile checks

| Type | Required fields | Meaning |
|---|---|---|
| `docker_instruction_present` | `instruction`; optional `argument_pattern`, `min_count` | instruction appears with arguments fully matching regex |
| `docker_instruction_absent` | `instruction` | instruction does not appear |

### Kubernetes checks

| Type | Required fields | Meaning |
|---|---|---|
| `k8s_value` | `path`; optional `kind`, `equals`/`pattern` | path exists/matches in first applicable object set |
| `k8s_no_latest_tag` | none | no workload image uses implicit/explicit latest |
| `k8s_resources` | none | every container/initContainer has cpu and memory requests and limits |
| `k8s_container_security` | none | containers enforce runAsNonRoot, no privilege escalation, and drop ALL capabilities |
| `k8s_service_selector_matches` | none | every Service selector matches at least one workload pod template label set |

`k8s_service_selector_matches` is relational evidence: it validates across objects rather than checking one YAML document in isolation.

### OpenTofu/Terraform checks

| Type | Required fields | Meaning |
|---|---|---|
| `tofu_block_present` | `block_type`; optional `labels`, `min_count` | matching top-level block exists |
| `tofu_value` | `block_type`; optional `labels`, `path`, `equals`/`pattern` | value exists/matches below the selected block |

Nested block lookup is intentionally first-match in v0.1. Use fixture IDs and small fixtures that make the intended object unambiguous.

## Verifier failure versus task failure

Invalid task schemas should ideally fail at load time. Unknown expectation types and expected operational verifier exceptions (`OSError`, `TypeError`, or `ValueError`, including normalized YAML/HCL parse errors) produce incomplete verification and terminal `verifier_failed` with `verifier_error` in the outcome reason. Other exceptions are verifier implementation defects and propagate loudly rather than being converted into a task outcome. By contrast, a syntactically invalid candidate configuration is a normal failed structural check because the verifier can still judge it.

## Authoring guidance

- Prefer a small number of meaningful, stable checks over dozens of brittle textual checks.
- Use structural format checks for validity and expectation checks for task intent.
- Avoid over-constraining incidental formatting unless formatting is the repair objective.
- Do not encode secrets or real customer infrastructure values.
- Relational checks are appropriate when the fault is relational (for example Service selectors and pod labels).
- If a solver can satisfy a check by making the configuration less meaningful, revise the check or add complementary constraints.
