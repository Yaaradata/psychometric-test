"""Startup wiring for the AI gateway (AI2).

`install(app, settings)` runs in `create_app`:
1. loads every prompt once (`PromptLoadError` stops startup: a broken image fails its health check
   instead of the first student's call);
2. installs OpenTelemetry with no exporter (ADR-0007);
3. puts `app.state.prompts` in place.

The gateway itself is built on first use (`gateway(app.state)`), so startup opens no database
connection, like the session routes' limiter. Tests set `app.state.ai_gateway` to a `FakeGateway`.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from app.ai.anthropic import AnthropicTransport
from app.ai.breaker import Breaker
from app.ai.contracts import Gateway
from app.ai.gateway import AiGateway, GatewayConfig
from app.ai.openrouter import HttpxTransport, Transport
from app.ai.prompts import PromptRegistry, load_prompts
from app.ai.store import PgAiStore
from app.ai.tracing import NoopTracer, Tracer, configure_otel
from app.config import Settings
from app.db.pools import Pools
from app.ratelimit import PgRateLimitStore, RateLimiter
from app.session.clock import utcnow

log = logging.getLogger("app.ai")


def build_transport(settings: Settings) -> Transport:
    key = settings.ai_api_key()
    if settings.ai_provider == "anthropic":
        return AnthropicTransport(api_key=key, client=None)
    return HttpxTransport(api_key=key, client=None)


def log_provider(settings: Settings) -> None:
    """One startup line: which provider is used and whether it has a key. Never the key."""
    cfg = GatewayConfig.from_settings(settings)
    log.info(
        "ai provider: %s (key %s; conversation model %r, report model %r, allow-list %s)",
        settings.ai_provider,
        "set" if settings.ai_api_key() else "EMPTY",
        cfg.model_conversation, cfg.model_report, list(cfg.provider_allowlist),
    )  # fmt: skip
    other = (
        settings.anthropic_api_key
        if settings.ai_provider == "openrouter"
        else (settings.openrouter_api_key)
    )
    if not settings.ai_api_key() and other is not None and other.get_secret_value():
        log.warning(
            "ai provider %s has no key but the other provider's key is set: "
            "set AI_PROVIDER to use it", settings.ai_provider,
        )  # fmt: skip


def build_gateway(settings: Settings, pools: Pools, *, tracer: Tracer | None = None) -> AiGateway:
    """The production gateway: OpenRouter or Anthropic (AI_PROVIDER), Postgres budget/log, breaker.
    No database connection is opened here (engines are lazy)."""
    engine = pools.student_engine()
    rstore = PgRateLimitStore(engine)
    breaker = Breaker(
        RateLimiter(rstore, settings, utcnow),
        rstore,
        limit=settings.ai_global_hourly_call_limit,
        rate_limit_key=settings.rate_limit_key.get_secret_value(),
        clock=utcnow,
    )
    return AiGateway(
        config=GatewayConfig.from_settings(settings),
        transport=build_transport(settings),
        store=PgAiStore(engine),
        breaker=breaker,
        tracer=tracer or NoopTracer(),
    )


def install(app: FastAPI, settings: Settings) -> PromptRegistry:
    prompts: PromptRegistry = load_prompts(Path(settings.prompts_dir))
    configure_otel(settings.otel_traces_exporter)
    log_provider(settings)
    app.state.prompts = prompts
    app.state.ai_gateway = None
    if settings.ai_gateway == "fake":  # Settings already refused this under APP_ENV=prod
        from app.ai.persona_fake import PersonaGateway

        app.state.ai_gateway = PersonaGateway()
    return prompts


def gateway(state: Any) -> Gateway:
    """The app's gateway (`AiGateway`, or the `FakeGateway` a test put on `app.state`)."""
    if getattr(state, "ai_gateway", None) is None:
        state.ai_gateway = build_gateway(state.settings, state.pools)
    return state.ai_gateway  # type: ignore[no-any-return]


async def aclose(state: Any) -> None:
    gw = getattr(state, "ai_gateway", None)
    if isinstance(gw, AiGateway):
        await gw.aclose()
