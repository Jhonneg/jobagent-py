"""Minimal LLM client. Pick a provider with LLM_PROVIDER = anthropic | openai | mock.

anthropic: ANTHROPIC_API_KEY, LLM_MODEL (default below)
openai:    OPENAI_API_KEY,    LLM_MODEL (default below)
mock:      no network; extract.py falls back to a rough keyword heuristic (for trying things offline)
"""

from __future__ import annotations

from collections.abc import Mapping

from .extract import Llm
from .http import HttpClient, UrllibClient

DEFAULT_MODELS = {"anthropic": "claude-haiku-5-5", "openai": "gpt-4.1-mini"}


def make_llm(
    env: Mapping[str, str], http: HttpClient | None = None, *, json_mode: bool = False
) -> Llm | None:
    """Build an LLM call for the provider in `env`, or None for "mock" (work offline).

    json_mode=True asks OpenAI for a JSON object (use it for extraction only). Prose such as the cover note
    must not use it: OpenAI returns HTTP 400 unless a message mentions JSON, and would reply in JSON anyway.
    Anthropic has no such switch; its extraction prompt already asks for JSON only.
    """
    provider = env.get("LLM_PROVIDER", "anthropic")
    if provider == "mock":
        return None
    client = http or UrllibClient(timeout=60)
    model = env.get("LLM_MODEL") or DEFAULT_MODELS.get(provider, "")

    if provider == "anthropic":
        anthropic_key = env.get("ANTHROPIC_API_KEY")
        if not anthropic_key:
            raise RuntimeError("Set ANTHROPIC_API_KEY (or LLM_PROVIDER=openai|mock)")

        def call_anthropic(system: str, user: str) -> str:
            res = client.post(
                "https://api.anthropic.com/v1/messages",
                {
                    "content-type": "application/json",
                    "x-api-key": anthropic_key,
                    "anthropic-version": "2023-06-01",
                },
                {
                    "model": model,
                    "max_tokens": 700,
                    "temperature": 0,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
            )
            if not res.ok:
                raise RuntimeError(f"Anthropic HTTP {res.status}: {res.text[:200]}")
            blocks = (res.data or {}).get("content") or []
            return "".join(str(b.get("text", "")) for b in blocks)

        return call_anthropic

    if provider == "openai":
        openai_key = env.get("OPENAI_API_KEY")
        if not openai_key:
            raise RuntimeError("Set OPENAI_API_KEY (or LLM_PROVIDER=anthropic|mock)")

        def call_openai(system: str, user: str) -> str:
            body: dict[str, object] = {
                "model": model,
                "temperature": 0,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            }
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            res = client.post(
                "https://api.openai.com/v1/chat/completions",
                {"content-type": "application/json", "authorization": f"Bearer {openai_key}"},
                body,
            )
            if not res.ok:
                raise RuntimeError(f"OpenAI HTTP {res.status}: {res.text[:200]}")
            choices = (res.data or {}).get("choices") or [{}]
            return str((choices[0].get("message") or {}).get("content") or "")

        return call_openai

    raise RuntimeError(f'Unknown LLM_PROVIDER "{provider}"')
