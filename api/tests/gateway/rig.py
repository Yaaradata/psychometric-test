"""Test rig for the AI gateway: a fake OpenRouter HTTP server, an in-memory budget/log store, the
real BE6 breaker on the in-memory rate-limit store, and a fake clock for the 3 s retry wait.

The fake server is an `httpx.MockTransport` behind the real `HttpxTransport`, so the request
body, headers and the per-attempt deadline go through the production code. No real key, no
network.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel, ConfigDict

from app.ai import contracts as c
from app.ai.anthropic import AnthropicTransport
from app.ai.breaker import Breaker
from app.ai.contracts import AiRequest
from app.ai.gateway import AiGateway, GatewayConfig
from app.ai.openrouter import HttpxTransport
from app.ai.prompts import Prompt, prompt_sha
from app.ai.store import AiCallRow, Reservation
from app.config import Settings
from app.ratelimit import RateLimiter
from app.safety.masker import mask
from tests.fakes import FakeRateStore, FrozenClock

ALLOWED = "AllowedCo"
MODEL = "vendor/model-small"


class WordOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


def make_prompt(job: str = c.WORD) -> Prompt:
    schema = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
        "additionalProperties": False,
    }
    system = f"You are the {job} job."
    return Prompt(job, "1.0", system, schema, prompt_sha(system, schema))


def reply(
    output: Any = None, *, provider: str = ALLOWED, status: int = 200, raw: str | None = None
) -> httpx.Response:
    content = (
        raw if raw is not None else json.dumps(output if output is not None else {"text": "hi"})
    )
    body = {
        "model": MODEL,
        "provider": provider,
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 10, "cost": 0.0001},
    }
    return httpx.Response(status, json=body)


@dataclass
class Sess:
    ai_calls_used: int = 0
    report_call_used: bool = False
    mode: str = "ai"
    mode_reason: str | None = None
    trace_ref: UUID = field(default_factory=uuid4)


@dataclass
class MemAiStore:
    sessions: dict[UUID, Sess] = field(default_factory=dict)
    rows: list[AiCallRow] = field(default_factory=list)

    async def reserve_conversation_call(self, session_id: UUID, cap: int) -> Reservation | None:
        s = self.sessions[session_id]
        if s.ai_calls_used >= cap:
            return None
        s.ai_calls_used += 1
        return Reservation(s.ai_calls_used, s.trace_ref)

    async def reserve_report_call(self, session_id: UUID) -> Reservation | None:
        s = self.sessions[session_id]
        if s.report_call_used:
            return None
        s.report_call_used = True
        return Reservation(s.ai_calls_used, s.trace_ref)

    async def set_tap_only(self, session_id: UUID, reason: str) -> bool:
        s = self.sessions[session_id]
        if s.mode != "ai":
            return False
        s.mode, s.mode_reason = "tap_only", reason
        return True

    async def insert_call(self, row: AiCallRow) -> None:
        self.rows.append(row)


Handler = Callable[[httpx.Request], Any]


class Rig:
    def __init__(self, settings: Settings, *, direct: bool = False, **cfg: Any) -> None:
        self.clock = FrozenClock()
        self.t = 0.0  # fake monotonic seconds; advanced by the fake sleep
        self.sleeps: list[float] = []
        self.requests: list[tuple[float, dict[str, Any], httpx.Headers]] = []
        self.script: list[Handler | httpx.Response] = []
        self.store = MemAiStore()
        self.rstore = FakeRateStore()
        self.breaker = Breaker(
            RateLimiter(self.rstore, settings, self.clock),
            self.rstore,
            limit=cfg.pop("hourly_limit", 1000),
            rate_limit_key="test-key",
            clock=self.clock,
        )
        base = GatewayConfig(
            model_conversation=MODEL,
            model_report=MODEL,
            provider_allowlist=(ALLOWED, "OtherAllowed"),
            timeout_conversation_s=0.2,
            timeout_report_s=0.5,
        )
        self.config = replace(base, **cfg)
        client = httpx.AsyncClient(transport=httpx.MockTransport(self._serve))
        self.gateway = AiGateway(
            config=self.config,
            transport=(AnthropicTransport if direct else HttpxTransport)(
                api_key="sk-test-not-real", client=client
            ),
            store=self.store,
            breaker=self.breaker,
            sleep=self._sleep,
            monotonic=lambda: self.t,
        )

    async def _sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s

    async def _serve(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((self.t, json.loads(request.content), request.headers))
        step = self.script.pop(0) if self.script else reply()
        if isinstance(step, httpx.Response):
            return step
        out = step(request)
        if asyncio.iscoroutine(out):
            out = await out
        assert isinstance(out, httpx.Response)
        return out

    def session(self, **kw: Any) -> UUID:
        sid = uuid4()
        self.store.sessions[sid] = Sess(**kw)
        return sid

    def request(
        self, sid: UUID, job: str = c.WORD, text: str = "I like drawing", **kw: Any
    ) -> AiRequest:
        user = {"slot": "interest", "student_text": mask(text)}
        return AiRequest(job=job, session_id=sid, prompt=make_prompt(job), user=user,
                         output_model=WordOut, **kw)  # fmt: skip


async def hang(_: httpx.Request) -> httpx.Response:
    await asyncio.sleep(5)  # longer than any test deadline: the attempt times out
    return reply()
