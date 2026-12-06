"""Experimental OpenAI-compatible chat-completions provider adapter.

No vendor endpoint or credential is built in.  The adapter can talk to a local
or commercial OpenAI-compatible HTTP API only when the caller explicitly
supplies a base URL and model.  It is intentionally small: one request, one
unified-diff response, no tool execution, and no production access.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any

from ..errors import ProviderError
from ..models import PatchProposal
from .base import SolverContext, SolverProvider

_SYSTEM_PROMPT = """You are a configuration-repair solver inside Practicum.
Return only a unified diff. Do not use Markdown fences or explanations.
Patch only files in the supplied isolated workspace. Never invent absolute paths.
The diff will be independently verified; do not claim success yourself.
"""


def _strip_optional_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped + ("\n" if not stripped.endswith("\n") else "")
    lines = stripped.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip() + "\n"


class OpenAICompatibleProvider(SolverProvider):
    """Minimal adapter for explicitly configured OpenAI-compatible APIs."""

    name = "openai-compatible/v0.1"

    def __init__(
        self,
        *,
        base_url: str | None,
        model: str | None,
        api_key_env: str | None = None,
        timeout_seconds: float = 30.0,
        extra_headers: Mapping[str, str] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/") if isinstance(base_url, str) and base_url.strip() else None
        self.model = model.strip() if isinstance(model, str) and model.strip() else None
        self.api_key_env = api_key_env
        self.timeout_seconds = timeout_seconds
        self.extra_headers = dict(extra_headers or {})
        if self.base_url is not None:
            parsed = urllib.parse.urlparse(self.base_url)
            if parsed.username or parsed.password:
                raise ValueError("base_url must not contain embedded credentials")
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("base_url must be an absolute http(s) URL")
        if not 0 < self.timeout_seconds <= 120:
            raise ValueError("timeout_seconds must be in the interval (0, 120]")

    def _endpoint(self) -> str:
        assert self.base_url is not None
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def _payload(self, context: SolverContext) -> dict[str, Any]:
        files = context.read_task_files()
        user_content = {
            "task": context.task.to_dict(),
            "iteration": context.iteration,
            "max_iterations": context.max_iterations,
            "verifier_feedback": list(context.verifier_feedback),
            "files": files,
            "response_format": "unified_diff_only",
        }
        return {
            "model": self.model,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(user_content, sort_keys=True, ensure_ascii=False)},
            ],
            "temperature": 0,
        }

    def propose(self, context: SolverContext) -> PatchProposal:
        if not self.base_url or not self.model:
            raise ProviderError(
                "OpenAI-compatible provider requires explicit base_url and model; neither is configured by default"
            )

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            **self.extra_headers,
        }
        if self.api_key_env:
            api_key = os.environ.get(self.api_key_env)
            if not api_key:
                raise ProviderError(f"environment variable {self.api_key_env!r} is not set")
            headers["Authorization"] = f"Bearer {api_key}"

        body = json.dumps(self._payload(context), ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self._endpoint(), data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                response_body = response.read(4 * 1024 * 1024)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ProviderError(f"OpenAI-compatible request failed without usable response: {exc}") from exc

        try:
            decoded = json.loads(response_body.decode("utf-8"))
            content = decoded["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderError("OpenAI-compatible response did not contain choices[0].message.content") from exc
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("OpenAI-compatible response content was empty or not a string")

        diff = _strip_optional_fence(content)
        if not diff.startswith(("--- ", "diff --git ")):
            raise ProviderError("model response did not start with a unified diff header")

        usage = decoded.get("usage") if isinstance(decoded, dict) else None
        metadata: dict[str, Any] = {
            "adapter": self.name,
            "endpoint_configured": True,
            "base_url_redacted": True,
            "usage": usage if isinstance(usage, Mapping) else None,
        }
        return PatchProposal(
            diff=diff,
            rationale="OpenAI-compatible model proposal; correctness is determined only by independent verification",
            provider=self.name,
            model=self.model,
            cost_usd=None,
            metadata=metadata,
        )
