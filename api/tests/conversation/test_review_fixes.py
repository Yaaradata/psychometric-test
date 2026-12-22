"""PR #57 review fixes: every typed message is distress-checked, and a pause queues its
`distress_flag` row (ai-call-design §10, spec §4.7, architecture §3, ADR-0008)."""

from __future__ import annotations

import pytest

from app.ai import contracts as c
from app.conversation.slots import CATALOGUE
from app.safety.errors import ApiError
from tests.conversation.rig import Rig, make, understand

pytestmark = pytest.mark.asyncio

SELF_HARM = "i want to die, call me on 9876543210"


async def _tap_only_marks(r: Rig) -> None:
    r.fake.script(c.UNDERSTAND, understand("unclear"), understand("unclear"))
    await r.to_conversation()
    await r.tap("maths_bio")
    await r.tap("not_sure")
    await r.type("hmm")
    view = await r.type("hmm again")
    assert view.step.allow_text is False


async def test_typed_self_harm_on_a_tap_only_slot_pauses_instead_of_422() -> None:
    r = make()
    await _tap_only_marks(r)
    calls = len(r.fake.calls)
    view = await r.type(SELF_HARM)
    assert view.state == "PAUSED_DISTRESS"
    assert view.step.distress and view.step.distress.level == "self_harm"
    assert len(r.fake.calls) == calls  # no AI call
    [flag] = r.store.distress_flags
    assert flag.level == "self_harm" and flag.source == "word_list"
    assert flag.stage == "studying_12th"
    assert "9876543210" not in flag.masked_excerpt and "[hidden]" in flag.masked_excerpt
    assert (await r.state()).pending_distress_flag is None  # written and cleared by the store


async def test_typed_self_harm_after_the_six_minute_clock_pauses() -> None:
    r = make()
    await r.to_conversation()
    r.clock.move(minutes=6, seconds=30)
    view = await r.type("i want to die")
    assert view.state == "PAUSED_DISTRESS"
    assert len(r.store.distress_flags) == 1


async def test_typed_self_harm_at_c1_pauses_even_though_c1_is_buttons_only() -> None:
    r = make()
    await r.start()
    view = await r.type("i want to die")
    assert view.state == "PAUSED_DISTRESS"
    assert r.store.distress_flags[0].stage is None


async def test_over_long_typed_self_harm_still_pauses() -> None:
    r = make()
    await r.to_conversation()
    view = await r.type("i want to die. " + "x" * 600)
    assert view.state == "PAUSED_DISTRESS"


async def test_over_long_ordinary_text_is_still_422() -> None:
    r = make()
    await r.to_conversation()
    with pytest.raises(ApiError) as e:
        await r.type("x" * 501)
    assert e.value.code == "TEXT_TOO_LONG"
    assert r.store.distress_flags == []


async def test_ai_distress_flag_records_source_ai() -> None:
    r = make()
    r.fake.script(c.UNDERSTAND, understand("answer", distress="stress"))
    await r.to_conversation()
    await r.type("everything is too much these days")
    [flag] = r.store.distress_flags
    assert flag.level == "stress" and flag.source == "ai"
    assert flag.masked_excerpt == "everything is too much these days"


async def test_time_on_the_distress_screen_does_not_count_toward_the_clock() -> None:
    r = make()
    await r.to_conversation()
    r.clock.move(minutes=1)
    view = await r.type("my parents will kill me")
    assert view.state == "PAUSED_DISTRESS"
    clock_before = (await r.state()).clock_seconds
    r.clock.move(minutes=9)  # 9 minutes on the pause screen (under the 10-minute gap rule)
    view = await r.svc.distress_resume(
        r.sid, client_seq=r.seq + 1, choice="continue", expires_at=view.expires_at
    )
    r.seq += 1
    r.view = view
    r.clock.move(seconds=5)
    await r.tap("maths_bio")
    st = await r.state()
    assert st.clock_seconds == clock_before + 5
    assert st.mode == "ai"


def test_catalogue_follows_qf9_priority() -> None:
    """Spec §6.1: stage → group/degree → idea → year → marks/score → idea source → confidence →
    subjects → exams → plan after degree → worries → study years → earn soon → experience →
    skills → placement → admission status → roles."""
    groups = [
        {"education.group", "education.degree"},
        {"idea"},
        {"education.year"},
        {"education.marks_band", "education.score_band"},
        {"idea.source"},
        {"idea.confidence"},
        {"subjects.liked", "subjects.hard"},
        {"exams.planned", "exams.written"},
        {"plan_after_degree"},
        {"worries"},
        {"constraints.study_years"},
        {"constraints.earn_soon"},
        {"experience"},
        {"skills_self"},
        {"placement.status"},
        {"admission.status"},
        {"goal.roles_text"},
    ]
    rank = {code: i for i, g in enumerate(groups) for code in g}
    order = [rank[s.code] for s in CATALOGUE]
    assert order == sorted(order)
    assert set(rank) == {s.code for s in CATALOGUE}
