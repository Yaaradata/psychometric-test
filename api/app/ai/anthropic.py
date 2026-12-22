"""Anthropic Messages API transport (ADR-0014): direct calls, no OpenRouter in between.

The gateway builds one request body (`openrouter.build_body`) and one reply shape. This transport
translates that body into a Messages API request and the reply back into the chat-completions
shape the gateway already reads, so timeouts, retry, budget, breaker, provider check and schema
validation are the same code for both providers. The serving provider is always "anthropic",
and it must be on the provider allow-list like any other.

Headers are the key, the API version and the content type only. No metadata/user id is sent.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from typing import Any, Final

import httpx

from app.ai.openrouter import HttpReply, TransportError, TransportTimeout, canonical_json

DEFAULT_BASE_URL: Final = "https://api.anthropic.com"
API_VERSION: Final = "2023-06-01"
PROVIDER: Final = "anthropic"


def build_messages_body(body: Mapping[str, Any]) -> dict[str, Any]:
    """Chat-completions body (from `build_body`) -> Messages API body."""
    messages = body["messages"]
    system = next(m["content"] for m in messages if m["role"] == "system")
    users = [m["content"] for m in messages if m["role"] == "user"]
    schema = body["response_format"]["json_schema"]["schema"]
    system = (
        f"{system}\n\nReply with exactly one JSON object and nothing else: no prose, no code "
        f"fence. It must validate against this JSON Schema:\n{canonical_json(schema)}"
    )
    return {
        "model": body["model"],
        "max_tokens": body["max_tokens"],
        "temperature": body["temperature"],
        "system": system,
        "messages": [{"role": "user", "content": u} for u in users],
    }


def to_chat_reply(data: Mapping[str, Any]) -> dict[str, Any]:
    """A Messages API reply -> the chat-completions shape the gateway parses."""
    blocks = data.get("content")
    text: str | None = None
    if isinstance(blocks, list) and data.get("stop_reason") != "refusal":
        parts = [
            b["text"]
            for b in blocks
            if isinstance(b, Mapping) and b.get("type") == "text" and isinstance(b.get("text"), str)
        ]
        text = "".join(parts) if parts else None
    usage = data.get("usage")
    u: Mapping[str, Any] = usage if isinstance(usage, Mapping) else {}
    return {
        "model": data.get("model"),
        "provider": PROVIDER,
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {
            "prompt_tokens": u.get("input_tokens"),
            "completion_tokens": u.get("output_tokens"),
            # no "cost": Anthropic does not return one, so ai_call.cost_usd stays null
        },
    }


class AnthropicTransport:
    """`POST {base_url}/v1/messages` with the same per-attempt deadline as `HttpxTransport`."""

    def __init__(
        self, *, api_key: str, base_url: str = DEFAULT_BASE_URL, client: httpx.AsyncClient | None
    ) -> None:
        self._url = base_url.rstrip("/") + "/v1/messages"
        self._headers = {
            "x-api-key": api_key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }
        self._client = client or httpx.AsyncClient(follow_redirects=False, trust_env=False)

    async def post(self, body: Mapping[str, Any], *, timeout: float) -> HttpReply:
        content = json.dumps(build_messages_body(body), ensure_ascii=False).encode("utf-8")
        try:
            async with asyncio.timeout(timeout):
                r = await self._client.post(
                    self._url,
                    content=content,
                    headers=self._headers,
                    timeout=httpx.Timeout(timeout),
                )
        except (TimeoutError, httpx.TimeoutException) as e:
            raise TransportTimeout() from e
        except httpx.HTTPError as e:
            raise TransportError(type(e).__name__) from e
        if not 200 <= r.status_code < 300:
            return HttpReply(r.status_code, r.text)
        try:
            data = r.json()
        except ValueError:
            return HttpReply(r.status_code, r.text)  # the gateway records non_json_body
        if not isinstance(data, dict) or data.get("type") == "error":
            return HttpReply(r.status_code, r.text)
        return HttpReply(r.status_code, json.dumps(to_chat_reply(data)))

    async def aclose(self) -> None:
        await self._client.aclose()
