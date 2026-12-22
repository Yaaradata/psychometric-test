"""OpenRouter Chat Completions: the request envelope and the HTTP transport (§3, ADR-0002).

This is the only module in the app that imports the HTTP client for AI calls. The rest of the
gateway talks to a `Transport`, so `FakeGateway` can swap in scripted replies.

Every request carries the provider controls: `only` = the allow-list, `data_collection = deny`,
`require_parameters = true` (route only to providers that honour `response_format`) and
`allow_fallbacks = true` within the allow-list. Headers are the key and the content type only:
no `user` field, no `HTTP-Referer`, no cookie, no session data.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol

import httpx

from app.ai.prompts import Prompt

DEFAULT_BASE_URL: Final = "https://openrouter.ai/api/v1"

# Per job (§3): temperature, max_tokens.
JOB_PARAMS: Final[Mapping[str, tuple[float, int]]] = {
    "word": (0.4, 120),
    "understand": (0.0, 400),
    "report": (0.3, 1600),
}


def build_body(
    prompt: Prompt, user: Mapping[str, Any], *, model: str, allowlist: Sequence[str]
) -> dict[str, Any]:
    temperature, max_tokens = JOB_PARAMS[prompt.job]
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": prompt.system},
            {"role": "user", "content": canonical_json(user)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": prompt.schema_name, "strict": True, "schema": prompt.schema},
        },
        "temperature": temperature,
        "max_tokens": max_tokens,
        "provider": {
            "only": list(allowlist),
            "data_collection": "deny",
            "require_parameters": True,
            "allow_fallbacks": True,
        },
    }


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class HttpReply:
    status: int
    text: str


class TransportTimeout(Exception):
    """The attempt's deadline passed."""


class TransportError(Exception):
    """Network or protocol failure before a status line came back."""


class Transport(Protocol):
    async def post(self, body: Mapping[str, Any], *, timeout: float) -> HttpReply: ...

    async def aclose(self) -> None: ...


class HttpxTransport:
    """`POST {base_url}/chat/completions` with a per-attempt deadline enforced twice: by httpx's
    connect/read/write/pool timeouts and by an asyncio deadline around the whole exchange."""

    def __init__(
        self, *, api_key: str, base_url: str = DEFAULT_BASE_URL, client: httpx.AsyncClient | None
    ) -> None:
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self._client = client or httpx.AsyncClient(follow_redirects=False, trust_env=False)

    async def post(self, body: Mapping[str, Any], *, timeout: float) -> HttpReply:
        content = json.dumps(body, ensure_ascii=False).encode("utf-8")
        try:
            async with asyncio.timeout(timeout):
                r = await self._client.post(
                    self._url,
                    content=content,
                    headers=self._headers,
                    timeout=httpx.Timeout(timeout),
                )
                return HttpReply(r.status_code, r.text)
        except (TimeoutError, httpx.TimeoutException) as e:
            raise TransportTimeout() from e
        except httpx.HTTPError as e:
            # Only the class name: an httpx message can include the URL, never the key, but keep
            # the log line free of anything request-shaped.
            raise TransportError(type(e).__name__) from e

    async def aclose(self) -> None:
        await self._client.aclose()
