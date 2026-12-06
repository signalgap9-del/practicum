# OpenAI-compatible adapter example

This adapter is optional and experimental. The default demo, tests, fixtures, and replay do not use it.

For a local OpenAI-compatible server:

```bash
practicum run \
  --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider openai-compatible \
  --openai-base-url http://127.0.0.1:11434/v1 \
  --openai-model your-local-model
```

If the endpoint requires a bearer token, put it in an environment variable and pass only the variable name:

```bash
export PRACTICUM_PROVIDER_KEY='redacted-local-value'
practicum run \
  --task fixtures/infra-config/dockerfile-latest-no-user \
  --provider openai-compatible \
  --openai-base-url http://127.0.0.1:11434/v1 \
  --openai-model your-local-model \
  --openai-api-key-env PRACTICUM_PROVIDER_KEY
```

The prompt includes fixture file contents. Use synthetic/redacted fixtures unless the endpoint is authorized for the data. The adapter does not execute tools and the runner still independently verifies any returned diff.
