"""YAA-198: the career a student types is matched in the REAL wiring (`build_controller`), not in
a hand-built Controller. The chosen career is what the quiz's reality check reads
(`confirmation_round.idea_choice`, see `PgQuizStore.idea_career`)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.ai import contracts as c
from app.ai.fake import FakeGateway
from app.conversation.service import ConversationService, InMemoryConversationStore
from app.conversation.wiring import build_controller
from app.kb.read.snapshot import KbSnapshot
from app.matching import Alias
from tests.conversation.rig import MovableClock, Rig, prompt, understand
from tests.matching.fakes import FakeMatchStore

pytestmark = pytest.mark.asyncio

CAREERS = {"CA_DOCTOR": "Doctor (MBBS)", "CA_VIDEO_EDITOR": "Video editor"}


def real_rig() -> Rig:
    snap = KbSnapshot.build(
        1, "R1", {"careers": [{"id": i, "title": t} for i, t in CAREERS.items()]}
    )
    fake = FakeGateway()
    state = SimpleNamespace(
        settings=SimpleNamespace(ai_call_cap=20),
        prompts={"understand": prompt("understand")},
        ai_gateway=fake,
    )
    store = FakeMatchStore(dict(CAREERS), [Alias("doctor", ("CA_DOCTOR",))])
    request: Any = SimpleNamespace(app=SimpleNamespace(state=state))
    ctl = build_controller(request, snap, store)
    mem = InMemoryConversationStore()
    return Rig(ConversationService(mem, ctl, MovableClock()), fake, mem, MovableClock(), ctl)


async def test_the_real_wiring_has_a_matcher_and_a_first_quiz_step() -> None:
    r = real_rig()
    assert r.ctl.matcher is not None
    assert r.ctl.first_quiz_step is not None and r.ctl.first_quiz_step().item_id


async def test_typed_doctor_is_offered_and_the_choice_is_kept_for_the_reality_check() -> None:
    r = real_rig()
    await r.to_conversation()
    await r.tap("maths_bio")
    r.fake.script(c.UNDERSTAND, understand("answer", []))
    await r.type("I want to be a doctor")
    for _ in range(40):
        assert r.view is not None
        if r.view.state != "CONVERSATION":
            break
        step = r.view.step
        if step.kind == "clarifier":
            await r.tap("new")
        elif step.slot == "idea":
            await r.tap("not_sure")
        elif step.slot and step.slot.endswith(".other"):
            await r.skip()
        else:
            await r.tap(r.first_option())
    assert r.view is not None and r.view.step.kind == "confirmation"
    assert [(o.value, o.label) for o in r.view.step.idea_choices or []] == [
        ("CA_DOCTOR", "Doctor (MBBS)")
    ]
    await r.confirm(idea="CA_DOCTOR")
    st = await r.state()
    assert st.idea_choice == "CA_DOCTOR"  # what PgQuizStore.idea_career reads
    done = await r.confirm(done=True)
    assert done.state == "QUIZ" and done.step.kind == "quiz_item" and done.step.item_id
