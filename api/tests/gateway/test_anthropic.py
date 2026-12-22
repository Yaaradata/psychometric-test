"""The direct Claude API transport behind the same gateway: a fake Messages API server
(`httpx.MockTransport`), no real key, no network."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.ai import contracts as c
from app.ai.anthropic import API_VERSION
from app.ai.gateway import GatewayConfig
from app.ai.wiring import build_transport
from app.config import Settings
from tests.gateway.rig import Rig, hang

MODEL = "claude-test-model-20260101"


def msg(
    output: Any = None, *, raw: str | None = None, stop: str = "end_turn", status: int = 200
) -> httpx.Response:
    text = raw if raw is not None else json.dumps(output if output is not None else {"text": "hi"})
    return httpx.Response(
        status,
        json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": MODEL,
            "content": [{"type": "text", "text": text}], "stop_reason": stop,
            "usage": {"input_tokens": 50, "output_tokens": 10},
        },
    )  # fmt: skip


@pytest.fixture
def settings(env: pytest.MonkeyPatch) -> Settings:
    return Settings(_env_file=None)


@pytest.fixture
def rig(settings: Settings) -> Rig:
    return Rig(settings, direct=True, provider="anthropic", provider_allowlist=("anthropic",))


def statuses(rig: Rig) -> list[tuple[int, str]]:
    return [(r.attempt, r.status) for r in rig.store.rows]


async def test_success_row_has_anthropic_provider_tokens_and_no_cost(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [msg()]
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok and out.output == {"text": "hi"}
    [row] = rig.store.rows
    assert (row.status, row.provider_used, row.model_used) == ("ok", "anthropic", MODEL)
    assert (row.tokens_in, row.tokens_out, row.cost_usd) == (50, 10, None)


async def test_request_is_a_messages_call_with_key_header_only(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [msg()]
    await rig.gateway.run(rig.request(sid))
    [(_, body, headers)] = rig.requests
    assert (
        headers["x-api-key"] == "sk-test-not-real" and headers["anthropic-version"] == API_VERSION
    )
    assert "authorization" not in headers
    assert set(body) == {"model", "max_tokens", "temperature", "system", "messages"}
    assert body["model"] == rig.config.model_conversation
    assert body["messages"][0]["role"] == "user" and "provider" not in body
    assert '"additionalProperties":false' in body["system"]  # the job schema is in the prompt
    assert str(sid) not in json.dumps(body)  # no session id leaves the app


async def test_timeout_then_ok(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [hang, msg()]
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok and out.attempts == 2 and rig.sleeps == [3.0]
    assert statuses(rig) == [(1, "timeout"), (2, "ok")]


@pytest.mark.parametrize("code", [429, 500, 529])
async def test_429_and_5xx_are_retried_then_tap_only(rig: Rig, code: int) -> None:
    sid = rig.session()
    rig.script = [httpx.Response(code, json={"type": "error"}), httpx.Response(code)]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.attempts == 2
    assert out.fallback == c.FALLBACK_TAP_ONLY and rig.store.sessions[sid].mode == "tap_only"
    assert [r.http_status for r in rig.store.rows] == [code, code]


async def test_401_is_not_retried(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [httpx.Response(401, json={"type": "error"})]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.attempts == 1 and statuses(rig) == [(1, "error")]


@pytest.mark.parametrize(
    "bad",
    [msg(raw="not json {"), msg({"text": 3, "extra": 1}), msg(raw="[1]"), msg(stop="refusal")],
)
async def test_invalid_output_is_retried_then_falls_back(rig: Rig, bad: httpx.Response) -> None:
    sid = rig.session()
    rig.script = [bad, bad]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.status == c.INVALID and out.attempts == 2
    assert rig.store.sessions[sid].mode == "tap_only"


_OBJ = '{"text": "hi"}'


@pytest.mark.parametrize(
    "raw",
    [
        f"```json\n{_OBJ}\n```",
        f"```\n{_OBJ}\n```\n",
        f"  \n{_OBJ}\n  ",
        f"Here is the JSON:\n{_OBJ}",
        f"Here you go:\n```json\n{_OBJ}\n```",
        _OBJ,
    ],
)
async def test_wrapped_json_is_accepted(rig: Rig, raw: str) -> None:
    sid = rig.session()
    rig.script = [msg(raw=raw)]
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok and out.attempts == 1 and out.output == {"text": "hi"}


@pytest.mark.parametrize(
    "raw", ['{"text": "hi"', f"{_OBJ} and then some prose", f"{_OBJ}\n{_OBJ}", "I cannot do that"]
)
async def test_partial_or_mixed_json_is_still_rejected(rig: Rig, raw: str) -> None:
    sid = rig.session()
    rig.script = [msg(raw=raw), msg(raw=raw)]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.status == c.INVALID
    errs = rig.store.rows[0].validation_errors
    assert errs[0] == "non_json" and errs[1].startswith("raw:")


async def test_non_json_head_is_masked_and_capped(rig: Rig) -> None:
    sid = rig.session()
    raw = "mail me at kid@example.com " + "x" * 400
    rig.script = [msg(raw=raw), msg(raw=raw)]
    await rig.gateway.run(rig.request(sid))
    head = rig.store.rows[0].validation_errors[1]
    assert "kid@example.com" not in head and len(head) <= len("raw:") + 200 + 20


async def test_non_json_http_body_is_invalid(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [httpx.Response(200, text="<html>"), msg()]
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok and statuses(rig) == [(1, "invalid"), (2, "ok")]


async def test_anthropic_must_be_on_the_allowlist(settings: Settings) -> None:
    rig = Rig(settings, direct=True, provider="anthropic", provider_allowlist=("SomeoneElse",))
    sid = rig.session()
    rig.script = [msg(), msg()]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.status == c.REJECTED_PROVIDER
    assert all(r.provider_used == "anthropic" and r.output is None for r in rig.store.rows)


async def test_kill_switch_and_cap_still_apply(settings: Settings) -> None:
    off = Rig(settings, direct=True, ai_enabled=False, provider_allowlist=("anthropic",))
    out = await off.gateway.run(off.request(off.session()))
    assert not out.ok and off.requests == []
    rig = Rig(settings, direct=True, provider_allowlist=("anthropic",))
    sid = rig.session(ai_calls_used=20)
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and rig.requests == []


# ------------------------------------------------------------------ config selection


def test_default_provider_is_openrouter(env: pytest.MonkeyPatch) -> None:
    s = Settings(_env_file=None)
    assert s.ai_provider == "openrouter"
    assert type(build_transport(s)).__name__ == "HttpxTransport"


def test_anthropic_selected_uses_its_key_models_and_allowlist(env: pytest.MonkeyPatch) -> None:
    env.setenv("AI_PROVIDER", "anthropic")
    env.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-secret")
    env.setenv("ANTHROPIC_MODEL_CONVERSATION", "claude-a-20260101")
    env.setenv("ANTHROPIC_MODEL_REPORT", "claude-b-20260101")
    env.setenv("OPENROUTER_MODEL_CONVERSATION", "vendor/x")
    env.setenv("AI_PROVIDER_ALLOWLIST", "anthropic")
    s = Settings(_env_file=None)
    cfg = GatewayConfig.from_settings(s)
    assert (cfg.model_conversation, cfg.model_report) == ("claude-a-20260101", "claude-b-20260101")
    assert cfg.provider_allowlist == ("anthropic",) and cfg.provider == "anthropic"
    assert type(build_transport(s)).__name__ == "AnthropicTransport"
    assert "dummy-anthropic-secret" not in repr(s)


def test_allowlist_falls_back_to_the_old_name(env: pytest.MonkeyPatch) -> None:
    env.setenv("OPENROUTER_PROVIDER_ALLOWLIST", "A, B")
    assert Settings(_env_file=None).provider_allowlist() == ("A", "B")
    env.setenv("AI_PROVIDER_ALLOWLIST", "anthropic")
    assert Settings(_env_file=None).provider_allowlist() == ("anthropic",)


def test_anthropic_needs_its_key_and_refuses_aliases(env: pytest.MonkeyPatch) -> None:
    env.setenv("AI_PROVIDER", "anthropic")
    with pytest.raises(ValueError, match="anthropic_api_key"):
        Settings(_env_file=None)
    env.setenv("ANTHROPIC_API_KEY", "x")
    env.setenv("ANTHROPIC_MODEL_REPORT", "claude-sonnet-latest")
    with pytest.raises(ValueError, match="aliases"):
        Settings(_env_file=None)


def test_anthropic_only_env_does_not_need_an_openrouter_key(env: pytest.MonkeyPatch) -> None:
    env.delenv("OPENROUTER_API_KEY")
    env.setenv("AI_PROVIDER", "anthropic")
    env.setenv("ANTHROPIC_API_KEY", "x")
    assert Settings(_env_file=None).ai_api_key() == "x"


def test_startup_log_names_the_provider_and_never_the_key(
    env: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from app.ai.wiring import log_provider

    env.setenv("OPENROUTER_API_KEY", "")
    env.setenv("ANTHROPIC_API_KEY", "dummy-anthropic-secret")
    caplog.set_level("INFO", logger="app.ai")
    log_provider(Settings(_env_file=None))
    text = caplog.text
    assert "ai provider: openrouter" in text and "set AI_PROVIDER" in text
    assert "dummy-anthropic-secret" not in text
