"""AI2 acceptance: the gateway against a fake OpenRouter server (no real key, no network)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import httpx
import pytest

from app.ai import contracts as c
from app.ai.inputs import ForbiddenInputError
from app.config import Settings
from app.safety.masker import UnmaskedTextError, mask
from tests.gateway.rig import ALLOWED, Rig, hang, reply


@pytest.fixture
def settings(env: pytest.MonkeyPatch) -> Settings:
    return Settings(_env_file=None)


@pytest.fixture
def rig(settings: Settings) -> Iterator[Rig]:
    yield Rig(settings)


def statuses(rig: Rig) -> list[tuple[int, str]]:
    return [(r.attempt, r.status) for r in rig.store.rows]


# ------------------------------------------------------------------ happy path and the request


async def test_ok_call_returns_validated_output_and_writes_one_row(rig: Rig) -> None:
    sid = rig.session()
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok and out.output == {"text": "hi"} and out.attempts == 1
    assert out.fallback == c.FALLBACK_NONE and out.tap_only_reason is None
    [row] = rig.store.rows
    assert (row.status, row.attempt, row.model_used, row.provider_used) == (
        "ok",
        1,
        rig.config.model_conversation,
        ALLOWED,
    )
    assert row.prompt_sha == rig.request(sid).prompt.sha and len(row.input_sha) == 64
    assert row.trace_ref == rig.store.sessions[sid].trace_ref
    assert rig.store.sessions[sid].ai_calls_used == 1


async def test_every_request_carries_provider_controls_and_strict_schema(rig: Rig) -> None:
    sid = rig.session()
    await rig.gateway.run(rig.request(sid))
    [(_, body, headers)] = rig.requests
    assert body["provider"] == {
        "only": [ALLOWED, "OtherAllowed"],
        "data_collection": "deny",
        "require_parameters": True,
        "allow_fallbacks": True,
    }
    rf = body["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["name"] == "word_v1"
    assert "user" not in body
    assert set(headers) >= {"authorization", "content-type"}
    assert "cookie" not in headers and "http-referer" not in headers


async def test_session_id_never_leaves_the_app(rig: Rig) -> None:
    sid = rig.session()
    await rig.gateway.run(rig.request(sid))
    sent = repr(rig.requests)
    assert str(sid) not in sent and sid.hex not in sent
    assert str(rig.store.sessions[sid].trace_ref) not in sent


# ------------------------------------------------------------------ retry once after 3 s


async def test_first_attempt_times_out_then_second_attempt_after_at_least_3s(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [hang, reply()]
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok and out.attempts == 2
    (t1, _, _), (t2, _, _) = rig.requests
    assert t2 - t1 >= 3.0 and rig.sleeps == [3.0]
    assert statuses(rig) == [(1, "timeout"), (2, "ok")]
    assert rig.store.rows[0].fallback == c.FALLBACK_NONE  # not final: no fallback on attempt 1


async def test_two_failures_give_fallback_and_session_goes_tap_only(rig: Rig) -> None:
    """AC-63."""
    sid = rig.session()
    rig.script = [hang, httpx.Response(503)]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.attempts == 2
    assert out.fallback == c.FALLBACK_TAP_ONLY and out.tap_only_reason == c.TAP_AI_FAILURES
    assert rig.store.sessions[sid].mode == "tap_only"
    assert rig.store.sessions[sid].mode_reason == "ai_failures"
    assert statuses(rig) == [(1, "timeout"), (2, "error")]
    assert rig.store.rows[-1].fallback == c.FALLBACK_TAP_ONLY


async def test_invalid_json_is_retried_then_falls_back(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [reply(raw="not json {"), reply({"text": 3, "extra": 1})]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.status == c.INVALID and out.attempts == 2
    assert statuses(rig) == [(1, "invalid"), (2, "invalid")]
    assert rig.store.rows[0].validation_errors == ("non_json", "raw:not json {")
    assert any(e.startswith("schema:") for e in rig.store.rows[1].validation_errors)
    assert out.fallback == c.FALLBACK_TAP_ONLY


async def test_invalid_then_valid_succeeds(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [reply(raw="[]"), reply({"text": "ok"})]
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok and out.output == {"text": "ok"}
    assert statuses(rig) == [(1, "invalid"), (2, "ok")]


async def test_job_check_failure_is_retried(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [reply({"text": "bad"}), reply({"text": "good"})]

    def check(o: dict[str, Any]) -> list[str]:
        return ["banned_word"] if o["text"] == "bad" else []

    out = await rig.gateway.run(rig.request(sid, validate=check))
    assert out.ok and rig.store.rows[0].validation_errors == ("banned_word",)


async def test_401_is_not_retried(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [httpx.Response(401)]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.attempts == 1 and rig.sleeps == []
    assert statuses(rig) == [(1, "error")] and rig.store.rows[0].http_status == 401


# ------------------------------------------------------------------ provider check


async def test_wrong_provider_is_rejected_and_retried(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [reply({"text": "from elsewhere"}, provider="SomeOtherCo"), reply()]
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok and out.output == {"text": "hi"}
    assert statuses(rig) == [(1, "rejected_provider"), (2, "ok")]
    first = rig.store.rows[0]
    assert first.provider_used == "SomeOtherCo" and first.output is None  # discarded unread


async def test_missing_provider_counts_as_wrong_provider(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [reply(provider=""), reply(provider="")]
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.status == c.REJECTED_PROVIDER


# ------------------------------------------------------------------ budget (AC-62)


async def test_after_20_calls_conversation_is_refused_but_report_is_allowed(rig: Rig) -> None:
    sid = rig.session(ai_calls_used=19)
    assert (await rig.gateway.run(rig.request(sid))).ok  # the 20th
    n_http = len(rig.requests)

    refused = await rig.gateway.run(rig.request(sid))
    assert not refused.ok and refused.status == c.SKIPPED_BUDGET and refused.attempts == 0
    assert refused.tap_only_reason == c.TAP_CAP
    assert len(rig.requests) == n_http  # no HTTP call
    assert rig.store.rows[-1].status == "skipped_budget"

    report = await rig.gateway.run(rig.request(sid, job=c.REPORT))
    assert report.ok and report.tap_only_reason is None
    assert rig.store.sessions[sid].report_call_used


async def test_report_has_one_slot_and_its_retry_is_inside_it(rig: Rig) -> None:
    sid = rig.session(ai_calls_used=20)
    rig.script = [hang, reply()]
    out = await rig.gateway.run(rig.request(sid, job=c.REPORT))
    assert out.ok and out.attempts == 2 and rig.sleeps == [3.0]
    again = await rig.gateway.run(rig.request(sid, job=c.REPORT))
    assert again.status == c.SKIPPED_BUDGET and again.fallback == c.FALLBACK_TEMPLATE
    assert rig.store.sessions[sid].mode == "ai"  # the report never changes the mode


async def test_each_conversation_attempt_uses_one_of_the_20(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [hang, reply()]
    await rig.gateway.run(rig.request(sid))
    assert rig.store.sessions[sid].ai_calls_used == 2


async def test_report_timeout_is_30s_and_conversation_8s_by_default(settings: Settings) -> None:
    from app.ai.gateway import GatewayConfig

    cfg = GatewayConfig.from_settings(settings)
    assert (cfg.timeout_conversation_s, cfg.timeout_report_s, cfg.retry_delay_s) == (8, 30, 3)
    assert cfg.call_cap == 20


# ------------------------------------------------------------------ kill switch and breaker


async def test_ai_disabled_refuses_with_no_http_call(settings: Settings) -> None:
    rig = Rig(settings, ai_enabled=False)
    sid = rig.session()
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and out.status == c.SKIPPED_DISABLED and out.tap_only_reason == "ai_disabled"
    assert rig.requests == [] and rig.store.sessions[sid].ai_calls_used == 0
    assert statuses(rig) == [(1, "skipped_disabled")]


async def test_breaker_open_refuses_with_no_http_call_and_one_security_event(
    settings: Settings,
) -> None:
    rig = Rig(settings, hourly_limit=2)
    a, b = rig.session(), rig.session()
    assert (await rig.gateway.run(rig.request(a))).ok
    assert (await rig.gateway.run(rig.request(a))).ok
    out = await rig.gateway.run(rig.request(b))
    out2 = await rig.gateway.run(rig.request(b, job=c.REPORT))
    assert out.status == out2.status == c.SKIPPED_BREAKER
    assert len(rig.requests) == 2
    assert rig.store.sessions[b].ai_calls_used == 0 and not rig.store.sessions[b].report_call_used
    assert rig.store.sessions[b].mode_reason == "breaker"
    assert [e["kind"] for e in rig.rstore.events] == ["ai_breaker_open"]


async def test_breaker_is_checked_before_the_session_budget(settings: Settings) -> None:
    rig = Rig(settings, hourly_limit=0)
    sid = rig.session(ai_calls_used=20)
    out = await rig.gateway.run(rig.request(sid))
    assert out.status == c.SKIPPED_BREAKER


async def test_budget_refusal_gives_the_breaker_slot_back(rig: Rig) -> None:
    sid = rig.session(ai_calls_used=20)
    await rig.gateway.run(rig.request(sid))
    assert all(r["count"] == 0 for r in rig.rstore.rows.values())


# ------------------------------------------------------------------ input check


async def test_unmasked_text_is_refused_before_anything(rig: Rig) -> None:
    sid = rig.session()
    req = rig.request(sid)
    raw = type(req)(job=req.job, session_id=sid, prompt=req.prompt,
                    user={"student_text": "call me on 9876543210"})  # fmt: skip
    with pytest.raises(UnmaskedTextError):
        await rig.gateway.run(raw)
    assert (
        rig.requests == [] and rig.store.rows == [] and rig.store.sessions[sid].ai_calls_used == 0
    )


async def test_rebuilt_text_with_a_phone_number_is_refused_anywhere(rig: Rig) -> None:
    sid = rig.session()
    req = rig.request(sid)
    bad = type(req)(job=req.job, session_id=sid, prompt=req.prompt,
                    user={"student_text": mask("hi"), "note": "ring 9876543210"})  # fmt: skip
    with pytest.raises(UnmaskedTextError):
        await rig.gateway.run(bad)


@pytest.mark.parametrize("key", ["session_id", "resume_code", "ip", "trace_ref", "cookie"])
async def test_identifier_fields_are_refused(rig: Rig, key: str) -> None:
    sid = rig.session()
    req = rig.request(sid)
    bad = type(req)(job=req.job, session_id=sid, prompt=req.prompt,
                    user={"student_text": mask("hi"), key: "x"})  # fmt: skip
    with pytest.raises(ForbiddenInputError):
        await rig.gateway.run(bad)
    assert rig.requests == []


async def test_session_uuid_inside_a_value_is_refused(rig: Rig) -> None:
    sid = rig.session()
    req = rig.request(sid)
    bad = type(req)(job=req.job, session_id=sid, prompt=req.prompt,
                    user={"student_text": mask("hi"), "context": f"ref {sid}"})  # fmt: skip
    with pytest.raises(ForbiddenInputError):
        await rig.gateway.run(bad)


# ------------------------------------------------------------------ ai_call rows (AC-67, part)


async def test_every_attempt_and_every_skip_has_an_ai_call_row(settings: Settings) -> None:
    rig = Rig(settings)
    sid = rig.session(ai_calls_used=17)
    rig.script = [hang, reply(), reply(provider="Nope")]
    first = await rig.gateway.run(rig.request(sid))  # timeout, ok   -> 2 rows
    second = await rig.gateway.run(rig.request(sid))  # rejected, skipped_budget -> 2 rows
    assert first.rows_written == second.rows_written == 2
    assert statuses(rig) == [
        (1, "timeout"),
        (2, "ok"),
        (1, "rejected_provider"),
        (2, "skipped_budget"),
    ]
    assert len(rig.requests) == 3
    for row in rig.store.rows:
        assert row.model_requested and row.prompt_version == "1.0" and row.masker_version


async def test_output_is_stored_masked(rig: Rig) -> None:
    sid = rig.session()
    rig.script = [reply({"text": "call 9876543210"})]
    out = await rig.gateway.run(rig.request(sid))
    assert out.ok
    assert "9876543210" not in repr(rig.store.rows[0].output)


async def test_missing_model_config_fails_without_http(settings: Settings) -> None:
    rig = Rig(settings, model_conversation="")
    sid = rig.session()
    out = await rig.gateway.run(rig.request(sid))
    assert not out.ok and rig.requests == []
    assert rig.store.rows[0].error_code == "model_not_configured"


async def test_soft_job_check_failure_records_check_fallback_and_keeps_session_mode(
    rig: Rig,
) -> None:
    """check_fallback: two job-check failures -> one final row with that fallback, no tap_only."""

    def only_hi(o: dict[str, Any]) -> list[str]:
        return [] if o.get("text") == "hi" else ["reply:ungrounded"]

    sid = rig.session()
    rig.script = [reply({"text": "no"}), reply({"text": "nope"})]
    req = replace(rig.request(sid), output_model=None, validate=only_hi,
                  check_fallback=c.FALLBACK_I_DONT_KNOW)  # fmt: skip
    out = await rig.gateway.run(req)
    assert not out.ok and out.attempts == 2 and out.tap_only_reason is None
    assert out.fallback == c.FALLBACK_I_DONT_KNOW
    assert [r.fallback for r in rig.store.rows] == [c.FALLBACK_NONE, c.FALLBACK_I_DONT_KNOW]
    assert rig.store.sessions[sid].mode_reason is None
    # A schema failure is not a soft failure: it still switches the session to tap_only.
    sid2 = rig.session()
    rig.script = [reply(raw="not json {"), reply({"text": 3, "extra": 1})]
    out = await rig.gateway.run(rig.request(sid2, check_fallback=c.FALLBACK_I_DONT_KNOW))
    assert out.fallback == c.FALLBACK_TAP_ONLY and out.tap_only_reason == "ai_failures"
