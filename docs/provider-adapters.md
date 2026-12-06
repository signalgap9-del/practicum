# Provider adapters

A provider is a patch proposer. It is deliberately small in scope: given a provider-visible task, isolated workspace, iteration number, and prior verifier feedback, return a unified diff.

## Provider contract

```python
class SolverProvider(ABC):
    name: str

    @abstractmethod
    def propose(self, context: SolverContext) -> PatchProposal:
        ...
```

`SolverContext` contains:

- `task`: `SolverTask` with ID, kind, title, summary, input files, goal, max iterations;
- `workspace`: isolated copied input tree;
- `iteration` and `max_iterations`;
- `verifier_feedback`: failing check messages from the previous iteration.

`SolverTask` does **not** include `verify.expectations`. This is an architectural separation. Do not circumvent it by passing oracle data through `goal` unless that data is legitimate operator intent.

Providers must return `PatchProposal` containing unified diff text, rationale, provider name, optional model, optional cost, and JSON-serializable metadata. They must not perform production mutation.

## Deterministic mock provider

`mock-rulebased/v0.1` is the default and reference provider.

Properties:

- fully offline;
- deterministic for identical inputs;
- no random seeds, API keys, model calls, or network access;
- narrow rule-based transformations for the included infrastructure pack;
- uses `goal.desired` as operator intent;
- raises `ProviderError` when it has no further repair.

The mock exists to prove the harness works end to end. It is not a model baseline, not a benchmark participant, and not evidence of intelligent repair.

Current rule families:

- GitHub Actions: permissions, timeout, environment, concurrency, `runs_on` normalization, missing trigger repair;
- Dockerfile: pin base image, replace `ADD`, add/change `EXPOSE`, add/change non-root `USER`, add missing command;
- Kubernetes: pin image, ports, resources, securityContext, Service selector alignment;
- OpenTofu/Terraform subset: required core/provider version insertion and targeted admin CIDR restriction.

The mock may rewrite formatting when YAML is round-tripped. That is acceptable for v0.1 fixtures but should not be generalized as desirable solver behavior.

## OpenAI-compatible adapter

`openai-compatible/v0.1` is experimental. It supports services exposing the chat-completions shape, including some local model servers and commercial APIs.

There is no default endpoint. This fails fast:

```bash
practicum run --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider openai-compatible
```

Explicit configuration is required:

```bash
practicum run --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider openai-compatible \
  --openai-base-url http://127.0.0.1:11434/v1 \
  --openai-model your-local-model
```

Optional bearer authentication uses an environment variable name rather than a command-line secret:

```bash
export PRACTICUM_EXAMPLE_API_KEY='...'
practicum run --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider openai-compatible \
  --openai-base-url https://provider.example/v1 \
  --openai-model model-name \
  --openai-api-key-env PRACTICUM_EXAMPLE_API_KEY
```

The URL above is illustrative syntax only; the project ships no commercial endpoint.

### Request behavior

The adapter sends one JSON chat-completions request containing:

- system instructions to return only a unified diff;
- provider-visible task metadata;
- input file contents;
- iteration and max iteration;
- prior verifier feedback, when present;
- `temperature: 0` where supported.

It does not implement tool calls, streaming, responses API variants, retries, rate-limit handling, batching, or provider-specific extensions. Those are future adapter design decisions, not hidden behavior.

### Response validation

The response must contain `choices[0].message.content` as non-empty text. Markdown fences are stripped conservatively. The content must begin with `--- ` or `diff --git `. The runner still performs full patch parsing, path safety, application, and independent verification. Model text is never trusted merely because it parses.

### Data and secret handling

- Base URLs containing embedded usernames/passwords are rejected.
- API key values are never command arguments and are not intentionally written to evidence.
- Endpoint URLs are not written to evidence in v0.1.
- File contents are sent to the configured endpoint. Do not use real secrets or customer configuration without authorization.

## Implementing a custom provider

A custom provider should:

1. read only the workspace and `SolverTask` contract;
2. return one unified diff per iteration;
3. keep rationale factual and modest;
4. include real cost only when actually known;
5. avoid embedding secret-like keys in metadata;
6. surface incapability with `ProviderError` instead of empty or decorative patches;
7. never treat verification feedback as a proof channel to game.

A provider that cannot operate offline is acceptable as an optional adapter, but the default test/demo path must remain offline.

## Provider failure semantics

- `ProviderError` means no usable proposal; the runner records it and continues bounded behavior according to whether a prior candidate exists.
- Any other provider exception is an adapter implementation defect and propagates loudly; adapters must wrap expected provider/protocol failures in `ProviderError`.
- Malformed unified diff is a patch apply error.
- Path traversal or unsafe patch shape is `unsafe_rejected` and terminates immediately.
- Correctness is never inferred from provider confidence, rationale, or successful patch application alone.
