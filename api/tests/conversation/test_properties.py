"""Property test: random answer sequences never ask more than 12 questions and never ask a filled
slot again (FR-15, AC-16, AC-19). Seeded `random`, so a failure is reproducible from its seed."""

from __future__ import annotations

import random
from typing import Any

import pytest

from app.ai import contracts as c
from app.ai.fake import Failure, fail
from app.conversation import slots as sl
from app.safety.errors import ApiError
from tests.conversation.rig import make, understand, word

pytestmark = pytest.mark.asyncio

RUNS = 300
STAGES = ("studying_12th", "finished_12th", "college_1_3", "final_year")


def _random_understand(
    rnd: random.Random, slot: str, options: list[str]
) -> dict[str, Any] | Failure:
    roll = rnd.random()
    if roll < 0.1:
        return fail(rnd.choice([c.TIMEOUT, c.INVALID, c.SKIPPED_BUDGET]))
    kind = rnd.choice(["answer", "answer", "unclear", "off_topic", "student_question", "dont_know"])
    items = []
    if kind == "answer" and options:
        items = [(slot, rnd.choice(options), rnd.choice([0.4, 0.8, 0.95]))]
    return understand(kind, items, reply=None)


@pytest.mark.parametrize("seed", range(RUNS))
async def test_random_sequences_respect_the_limits(seed: int) -> None:
    rnd = random.Random(seed)
    r = make(jobs=("word", "understand"))
    stage = rnd.choice(STAGES)
    await r.to_conversation(stage)
    view = r.view
    assert view is not None
    closed: set[str] = set()
    steps = 0
    while view.state == "CONVERSATION":
        steps += 1
        assert steps < 200, "the conversation must end"
        slot = str(view.step.slot)
        assert slot not in closed, f"seed {seed}: {slot} asked after it was filled"
        assert view.progress.questions_used <= 12
        opts = [o.value for o in view.step.options or []]
        r.fake.scripts[c.WORD].clear()
        if rnd.random() < 0.5:
            r.fake.script(c.WORD, word(rnd.choice([slot, "worries"]), "Tell me more about it?"))
        else:
            r.fake.script(c.WORD, fail(c.TIMEOUT))
        r.clock.move(seconds=rnd.choice([5, 20, 60, 700]))
        choice = rnd.random()
        try:
            if choice < 0.35 and view.step.allow_text:
                r.fake.scripts[c.UNDERSTAND].clear()
                r.fake.script(c.UNDERSTAND, _random_understand(rnd, slot, opts))
                view = await r.type(rnd.choice(["maybe", "what is neet", "cricket", "idk"]))
            elif choice < 0.5 and view.step.allow_skip:
                view = await r.skip()
            elif opts:
                pick = rnd.choice(opts)
                view = await r.tap([pick] if view.step.multi and pick != sl.NOT_SURE else pick)
            else:
                view = await r.skip()
        except ApiError as e:
            assert e.status in (409, 422), (seed, e.code)
            if e.status == 409 and e.code == "SESSION_PAUSED":
                break
            continue
        st = await r.state()
        if view.state == "PAUSED_DISTRESS":
            break
        for code, s in st.slots.items():
            if s.status != "open" and code != view.step.slot:
                closed.add(code)
        assert st.questions_used <= 12
    st = await r.state()
    assert st.questions_used <= 12
    if st.state == "CONFIRMATION":
        # Every applicable slot is filled or unknown; C4/C5 stay open only without an idea.
        for s in r.ctl.catalogue.applicable(st.stage):
            if s.code in st.slots and st.slots[s.code].status == "open":
                assert s.needs_idea, (seed, s.code)
