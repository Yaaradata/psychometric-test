"""FakeGateway keeps the gateway's contract; the app wires a lazy gateway; tracing is a no-op."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.ai import contracts as c
from app.ai import wiring
from app.ai.contracts import AiRequest
from app.ai.fake import FakeGateway, fail
from app.ai.gateway import AiGateway
from app.ai.tracing import NoopTracer, configure_otel
from app.config import Settings
from app.main import create_app
from app.safety.masker import UnmaskedTextError, mask
from tests.gateway.rig import WordOut, make_prompt


def req(job: str = c.WORD, **kw: object) -> AiRequest:
    return AiRequest(job=job, session_id=uuid4(), prompt=make_prompt(job),
                     user={"student_text": mask("I like maths")}, output_model=WordOut,
                     **kw)  # type: ignore[arg-type]  # fmt: skip


async def test_fake_returns_scripted_outputs_in_order_and_records_calls() -> None:
    fake = FakeGateway().script(c.WORD, {"text": "one"}, {"text": "two"})
    assert (await fake.run(req())).output == {"text": "one"}
    assert (await fake.run(req())).output == {"text": "two"}
    assert [r.job for r in fake.calls] == ["word", "word"]


async def test_fake_scripted_failure_gives_fallback_and_tap_only() -> None:
    fake = FakeGateway().script(c.UNDERSTAND, fail("timeout")).script(c.REPORT, fail("error"))
    out = await fake.run(req(c.UNDERSTAND))
    assert (
        not out.ok and out.fallback == c.FALLBACK_TAP_ONLY and out.tap_only_reason == "ai_failures"
    )
    rep = await fake.run(req(c.REPORT))
    assert rep.fallback == c.FALLBACK_TEMPLATE and rep.tap_only_reason is None


async def test_fake_scripted_skip_maps_to_mode_reason() -> None:
    fake = FakeGateway().script(c.WORD, fail(c.SKIPPED_BUDGET))
    out = await fake.run(req())
    assert out.status == c.SKIPPED_BUDGET and out.tap_only_reason == c.TAP_CAP and out.attempts == 0


async def test_fake_validates_output_like_the_gateway() -> None:
    fake = FakeGateway().script(c.WORD, {"text": 1, "x": 2})
    out = await fake.run(req())
    assert not out.ok and out.status == c.INVALID and out.validation_errors


async def test_fake_unscripted_call_fails_visibly() -> None:
    out = await FakeGateway().run(req())
    assert not out.ok and out.status == c.ERROR


async def test_fake_refuses_unmasked_input() -> None:
    bad = AiRequest(job=c.WORD, session_id=uuid4(), prompt=make_prompt(),
                    user={"student_text": "raw text"})  # fmt: skip
    with pytest.raises(UnmaskedTextError):
        await FakeGateway().run(bad)


def test_fail_rejects_ok() -> None:
    with pytest.raises(ValueError):
        fail("ok")


def test_app_builds_the_real_gateway_lazily_and_tests_can_swap_in_the_fake(
    env: pytest.MonkeyPatch,
) -> None:
    # A well-formed URL: the engine is created but never connects in this test.
    env.setenv("DATABASE_URL_STUDENT", "postgresql+psycopg://u:p@127.0.0.1:9/none")
    state = create_app(Settings(_env_file=None)).state
    assert state.ai_gateway is None  # no engine or HTTP client at startup
    gw = wiring.gateway(state)
    assert isinstance(gw, AiGateway) and wiring.gateway(state) is gw
    fake = FakeGateway()
    state.ai_gateway = fake
    assert wiring.gateway(state) is fake


def test_noop_tracer_and_otel_without_exporter() -> None:
    t = NoopTracer()
    t.start_session_trace("ref")
    t.end(t.span("word", {}), {"x": 1}, "ok")
    configure_otel("none")
    with pytest.raises(ValueError):
        wiring_mod_otel_reset_and_try("otlp")


def wiring_mod_otel_reset_and_try(exporter: str) -> None:
    import app.ai.tracing as tr

    was = tr._configured
    tr._configured = False
    try:
        configure_otel(exporter)
    finally:
        tr._configured = was
