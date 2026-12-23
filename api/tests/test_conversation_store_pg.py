"""PgConversationStore against a throwaway PostgreSQL as role `app_student` (skipped without
TEST_DATABASE_URL, like the session store test): round trip, replay row, seq guard, flag."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.conversation.state import ConversationState, DistressFlag
from app.conversation.store import PgConversationStore
from app.safety.errors import ApiError
from app.session.store import PgSessionStore
from tests.test_session_store_pg import (  # noqa: F401 - fixtures
    BASE,
    _new,
    admin,
    db_url,
    engine,
)

pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")
NOW = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)


async def test_round_trip_replay_guard_and_distress_flag(
    engine: AsyncEngine,  # noqa: F811
    admin: AsyncEngine,  # noqa: F811
) -> None:
    _, _, row = await _new(PgSessionStore(engine), 40)
    store = PgConversationStore(engine)
    stored = await store.load(row.id)
    assert stored is not None and stored.state.state == "NEW" and stored.last_seq == 0

    st = stored.state
    st.stage, st.state, st.current_slot = "studying_12th", "CONVERSATION", "education.group"
    st.slot("stage").status, st.slot("stage").value = "filled", "studying_12th"
    st.slot("goal.worries").status = "unknown"
    st.unknown_slots = ["goal.worries"]
    st.current_text, st.current_source, st.clock_seconds = "Which group?", "ai", 42.5
    st.mode, st.mode_reason = "tap_only", "clock"
    st.student_questions = ["what is neet"]
    stored.last_seq = 1
    await store.save(row.id, stored, seq=1, response={"state": "CONVERSATION"}, now=NOW)

    back = await store.load(row.id)
    assert (
        back is not None and back.last_seq == 1 and back.responses[1] == {"state": "CONVERSATION"}
    )
    b = back.state
    assert (b.state, b.stage, b.current_slot) == (
        "CONVERSATION",
        "studying_12th",
        "education.group",
    )
    assert b.slots["stage"].value == "studying_12th" and b.slots["goal.worries"].status == "unknown"
    assert (b.mode, b.mode_reason, b.clock_seconds) == ("tap_only", "clock", 42.5)
    assert b.current_text == "Which group?" and b.student_questions == ["what is neet"]

    stale = await store.load(row.id)
    assert stale is not None
    stale.last_seq = 2
    await store.save(row.id, back, seq=2, response={"n": 2}, now=NOW)
    with pytest.raises(ApiError) as exc:  # `stale` was loaded before seq 2 was saved
        await store.save(row.id, stale, seq=2, response={"n": 2}, now=NOW)
    assert exc.value.code == "SEQ_GAP"

    paused = await store.load(row.id)
    assert paused is not None
    ps: ConversationState = paused.state
    ps.paused_from, ps.distress_level, ps.state = "CONVERSATION", "self_harm", "PAUSED_DISTRESS"
    ps.pending_distress_flag = DistressFlag(
        "self_harm", "word_list", "an excerpt", "studying_12th", NOW
    )
    await store.save(row.id, paused, seq=None, response=None)
    async with admin.connect() as c:
        flags = (await c.execute(text("SELECT level, source, stage FROM distress_flag"))).all()
        kinds = (
            (
                await c.execute(
                    text("SELECT kind FROM session_event WHERE session_id = :i ORDER BY id"),
                    {"i": row.id},
                )
            )
            .scalars()
            .all()
        )
    assert ("self_harm", "word_list", "studying_12th") in [tuple(f) for f in flags]
    assert "distress_pause" in kinds and "mode_switch" in kinds


async def test_confirmation_round_row_feeds_the_quiz_idea_career(
    engine: AsyncEngine,  # noqa: F811
    admin: AsyncEngine,  # noqa: F811
) -> None:
    from app.quiz.store import PgQuizStore

    _, _, row = await _new(PgSessionStore(engine), 41)
    store = PgConversationStore(engine)
    stored = await store.load(row.id)
    assert stored is not None
    st = stored.state
    st.stage, st.state = "studying_12th", "CONFIRMATION"
    st.slot("education.group").status = "filled"
    st.slot("education.group").value = "commerce"
    st.idea_choices = [("c_doctor", "Doctor")]
    g = st.slot("education.group")
    g.clarified, g.highlighted, g.other_words = True, True, "home science"
    g.group_words = "biology, no maths"
    st.pending = {"kind": "other_text", "slot": "education.group"}
    await store.save(row.id, stored, seq=None, response=None, now=NOW)
    assert await PgQuizStore(engine).idea_career(row.id) is None
    back = await store.load(row.id)  # BE11 flags, "Other" words and the sub-step survive
    assert back is not None
    bg = back.state.slots["education.group"]
    assert (bg.clarified, bg.highlighted, bg.other_words) == (True, True, "home science")
    assert bg.group_words == "biology, no maths"
    assert back.state.pending == {"kind": "other_text", "slot": "education.group"}
    st.pending = None

    st.idea_choice, st.profile_confirmed, st.state = "c_doctor", True, "QUIZ"
    st.corrections = [{"slot": "education.group", "value": "arts"}]
    stored.last_seq = 1
    await store.save(row.id, stored, seq=1, response={"state": "QUIZ"}, kind="confirm", now=NOW)
    assert await PgQuizStore(engine).idea_career(row.id) == "c_doctor"
    async with admin.connect() as conn:
        got = (
            await conn.execute(
                text(
                    "SELECT idea_choices, confirmed_at IS NOT NULL FROM confirmation_round "
                    "WHERE session_id = :id"
                ),
                {"id": row.id},
            )
        ).one()
    assert list(got[0]) == ["c_doctor"] and got[1] is True
