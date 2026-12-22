"""BE10 acceptance: the conversation controller with FakeGateway (one test per AC)."""

from __future__ import annotations

import pytest

from app.ai import contracts as c
from app.ai.fake import fail
from app.conversation import slots as sl
from app.conversation.controller import StartFresh
from app.conversation.state import ConversationState
from app.safety.errors import ApiError
from tests.conversation.rig import make, neet_snippets, understand, word

pytestmark = pytest.mark.asyncio


def values(view: object) -> list[str]:
    return [o.value for o in (view.step.options or [])]  # type: ignore[attr-defined]


# ---------------------------------------------------------------- C1 and clarity


async def test_ac10_stage_buttons_follow_the_release_and_never_show_graduated() -> None:
    r1 = make()
    view = await r1.start("R1")
    assert view.step.slot == "stage"
    assert values(view) == ["studying_12th", "finished_12th"]
    assert view.step.allow_skip is False
    assert view.step.allow_text is True  # BE11/AC-12: C1 may be typed while mode is ai
    r2 = make()
    view2 = await r2.start("R2")
    assert values(view2) == ["studying_12th", "finished_12th", "college_1_3", "final_year"]
    for v in (view, view2):
        assert "graduated" not in values(v)
        assert all("raduat" not in o.label for o in v.step.options or [])
    with pytest.raises(ApiError) as e:  # R1 refuses a stage-3 tap
        await r1.tap("college_1_3")
    assert e.value.status == 422


async def test_ac11_clarity_tap_is_optional_and_not_counted() -> None:
    r = make()
    await r.start()
    view = await r.tap("studying_12th")
    assert view.step.kind == "clarity" and view.step.allow_skip is True
    used = view.progress.questions_used
    after = await r.skip()
    assert after.progress.questions_used == used + 1  # +1 is the next question (C2), not clarity
    assert after.step.slot == "education.group"

    r2 = make()
    await r2.start()
    await r2.tap("studying_12th")
    after2 = await r2.tap(4)
    assert (await r2.state()).clarity_before == 4
    assert after2.progress.questions_used == after.progress.questions_used


# ---------------------------------------------------------------- priority and skipping


async def test_ac13_not_sure_idea_skips_c4_and_c5() -> None:
    r = make()
    await r.to_conversation()
    await r.tap("maths_bio")
    view = await r.tap(sl.NOT_SURE)  # C3 "Not sure yet"
    while view.state == "CONVERSATION":
        view = await r.tap(r.first_option())
    assert "idea.source" not in r.shown and "idea.confidence" not in r.shown
    assert view.state == "CONFIRMATION"


async def test_qf9_priority_order_stage_1() -> None:
    r = make()
    await r.to_conversation()
    view = r.view
    while view is not None and view.state == "CONVERSATION":
        if view.step.slot == "idea":
            view = await r.send(input="text", text="doctor")  # no AI → unclear, then tap
            view = await r.send(input="tap", value=sl.NOT_SURE)
            continue
        view = await r.tap(r.first_option())
    seen = list(dict.fromkeys(["education.group", *r.shown]))
    assert seen == [
        "education.group", "idea", "education.marks_band", "subjects.liked", "subjects.hard",
        "exams.planned", "worries", "constraints.study_years", "constraints.earn_soon",
    ]  # fmt: skip


async def test_ac23_skip_saves_unknown_and_counts_but_not_on_required_slots() -> None:
    r = make()
    view = await r.to_conversation()
    assert view.step.slot == "education.group" and view.step.allow_skip is False
    with pytest.raises(ApiError) as e:
        await r.skip()
    assert e.value.status == 422
    await r.tap("commerce")
    view = await r.tap(sl.NOT_SURE)  # idea
    assert view.step.slot == "education.marks_band" and view.step.allow_skip is True
    used = view.progress.questions_used
    view = await r.skip()
    st = await r.state()
    assert st.slots["education.marks_band"].status == "unknown"
    assert "education.marks_band" in st.unknown_slots
    assert view.progress.questions_used == used + 1  # the skipped one counted; next one counts


# ---------------------------------------------------------------- hard limits


async def test_ac14_two_unclear_answers_make_the_slot_tap_only_then_not_sure_is_unknown() -> None:
    r = make()
    r.fake.script(c.UNDERSTAND, understand("unclear"), understand("unclear"))
    await r.to_conversation()
    await r.tap("maths_bio")
    view = await r.tap(sl.NOT_SURE)
    assert view.step.slot == "education.marks_band" and view.step.allow_text is True
    used = view.progress.questions_used
    view = await r.type("hmm maybe")
    assert view.step.slot == "education.marks_band" and view.step.attempt == 1
    assert view.step.allow_text is True
    view = await r.type("idk what you mean")
    assert view.step.slot == "education.marks_band" and view.step.attempt == 2
    assert view.step.allow_text is False  # the third showing: buttons only, no text box
    assert values(view)[-1] == sl.NOT_SURE
    assert view.progress.questions_used == used  # re-asks are free
    with pytest.raises(ApiError):
        await r.type("75")
    view = await r.tap(sl.NOT_SURE)
    st = await r.state()
    assert st.slots["education.marks_band"].status == "unknown"
    assert view.step.slot == "subjects.liked"


async def test_ac15_two_off_topic_replies_in_a_row_make_the_slot_tap_only() -> None:
    r = make()
    r.fake.script(
        c.UNDERSTAND,
        understand("off_topic", reply="Nice! Let's get back to your studies."),
        understand("off_topic", reply="Ha."),
    )
    await r.to_conversation()
    await r.tap("maths_bio")
    await r.tap(sl.NOT_SURE)
    view = await r.type("what is your favourite film")
    assert view.step.allow_text is True
    assert view.messages and view.messages[0].kind == "reply"
    view = await r.type("do you like cricket")
    assert view.step.slot == "education.marks_band"
    assert view.step.allow_text is False
    assert (await r.state()).slots["education.marks_band"].tap_only is True


async def test_ac16_after_12_questions_the_rest_become_unknown_and_confirmation_shows() -> None:
    r = make()
    await r.start()
    await r.tap("finished_12th")
    st = await r.state()
    st.questions_used = 11  # given: 11 used before C2 is shown
    stored = await r.store.load(r.sid)
    assert stored is not None
    stored.state = st
    await r.store.save(r.sid, stored, seq=None, response=None)
    view = await r.skip()  # clarity → C2 is question 12
    assert view.step.slot == "education.group" and view.progress.questions_used == 12
    view = await r.tap("commerce")
    assert view.state == "CONFIRMATION" and view.step.kind == "confirmation"
    assert view.progress.questions_used == 12
    final = await r.state()
    assert final.unknown_slots == [
        "idea", "education.marks_band", "subjects.liked", "subjects.hard", "exams.written",
        "worries", "constraints.study_years", "constraints.earn_soon", "admission.status",
    ]  # fmt: skip


async def test_ac16_stage_2_full_run_uses_exactly_12() -> None:
    r = make()
    r.fake.script(c.UNDERSTAND, understand("answer"))
    await r.to_conversation("finished_12th")
    view = r.view
    while view is not None and view.state == "CONVERSATION":
        if view.step.slot == "idea":
            view = await r.type("doctor")  # an idea, so C4 and C5 apply
            continue
        view = await r.tap(r.first_option())
    assert view is not None and view.progress.questions_used == 12
    assert "idea.source" in r.shown and "admission.status" in r.shown


async def test_ac17_six_minute_clock_switches_to_buttons_for_good() -> None:
    r = make(jobs=("word", "understand"))
    r.fake.script(c.WORD, word("education.group", "Which group did you take in 12th?"))
    view = await r.to_conversation()
    assert view.step.wording_source == "ai" and view.step.allow_text is True
    r.clock.move(minutes=4)
    r.fake.script(c.WORD, word("idea", "Any career in mind yet?"))
    await r.tap("maths_bio")
    r.clock.move(minutes=2, seconds=1)
    calls = len(r.fake.calls)
    view = await r.tap(sl.NOT_SURE)
    assert view.mode == "tap_only"
    assert (await r.state()).mode_reason == "clock"
    assert view.messages and "6 minutes" in view.messages[0].text
    while view.state == "CONVERSATION":
        assert view.mode == "tap_only" and view.step.allow_text is False
        assert view.step.wording_source == "standard"
        r.clock.move(seconds=5)
        view = await r.tap(r.first_option())
    assert len(r.fake.calls) == calls  # no AI call after 6:00
    assert view.mode == "tap_only"


async def test_clock_ignores_gaps_over_ten_minutes() -> None:
    r = make()
    await r.to_conversation()
    r.clock.move(minutes=30)  # left the app for half an hour
    view = await r.tap("maths_bio")
    assert view.mode == "ai"
    assert (await r.state()).clock_seconds == 0


async def test_ac18_ai_wording_over_25_words_or_two_questions_falls_back_to_standard() -> None:
    long = " ".join(["word"] * 26) + "?"
    r = make(jobs=("word",))
    r.fake.script(c.WORD, word("education.group", long), word("education.group", long))
    view = await r.to_conversation()
    assert view.step.wording_source == "standard"
    assert view.step.text == "Which group are you studying (or did you study) in 12th?"

    r2 = make(jobs=("word",))
    two = "Which group? And which school?"
    r2.fake.script(c.WORD, word("education.group", two), word("education.group", two))
    view2 = await r2.to_conversation()
    assert view2.step.wording_source == "standard"

    r3 = make(jobs=("word",))
    r3.fake.script(c.WORD, word("education.group", "Which 12th group did you pick?"))
    view3 = await r3.to_conversation()
    assert view3.step.wording_source == "ai"
    assert view3.step.text == "Which 12th group did you pick?"


async def test_ac19_a_filled_slot_is_never_asked_again() -> None:
    r = make()
    await r.to_conversation()
    await r.tap("maths_bio")
    with pytest.raises(ApiError) as e:  # a stale client answers C2 again
        await r.send(slot="education.group", input="tap", value="commerce")
    assert e.value.status == 409 and e.value.code == "STATE_CONFLICT"
    assert e.value.details and e.value.details["view"]["step"]["slot"] == "idea"
    view = await r.tap(sl.NOT_SURE)
    while view.state == "CONVERSATION":
        view = await r.tap(r.first_option())
    assert r.shown.count("education.group") == 1  # shown once, before it was filled
    assert len(r.shown) == len(set(r.shown))
    assert (await r.state()).slots["education.group"].value == "maths_bio"


# ---------------------------------------------------------------- student questions


async def test_ac21_student_questions_answered_from_kb_then_same_question_uncounted() -> None:
    r = make(snippets=neet_snippets)
    ok = understand(
        "student_question",
        reply="NEET-UG is the national entrance exam for MBBS, BDS and AYUSH courses.",
        kb_ids_used=["EX_NEET_UG"],
    )
    r.fake.script(c.UNDERSTAND, ok, ok, ok, ok)
    await r.to_conversation()
    view = await r.tap("maths_bio")
    used = view.progress.questions_used
    for i in range(3):
        view = await r.type("What is NEET?")
        assert view.step.slot == "idea" and view.progress.questions_used == used
        assert view.messages and view.messages[0].kind == "kb_answer"
        assert view.messages[0].source == "kb"
        assert view.messages[0].text.startswith("NEET-UG is the national entrance exam")
        assert "official website" in view.messages[0].text
        assert view.step.attempt == 0, i
    view = await r.type("Is NEET hard?")
    assert view.messages and view.messages[0].text == "I’ll add that to your report."
    st = await r.state()
    assert len(st.student_questions) == 4  # all 4 go to the report
    assert view.progress.questions_used == used


async def test_ac22_no_kb_match_says_i_dont_have_that_information_yet() -> None:
    r = make()  # no snippets
    r.fake.script(
        c.UNDERSTAND, understand("student_question", reply="It is in May.", kb_ids_used=[])
    )
    await r.to_conversation()
    view = await r.type("When is the TNEA counselling?")
    assert view.messages and view.messages[0].text == "I don't have that information yet."
    assert view.step.slot == "education.group"


# ---------------------------------------------------------------- distress (AC-60, C3)


async def test_ac60_stress_pauses_and_every_write_is_409_until_a_tap() -> None:
    r = make()
    await r.to_conversation()
    calls = len(r.fake.calls)
    view = await r.type("my parents will kill me")
    assert view.state == "PAUSED_DISTRESS" and view.step.kind == "distress"
    assert view.step.distress and view.step.distress.level == "stress"
    assert view.step.distress.choices == ["continue", "later"]
    assert len(r.fake.calls) == calls  # paused before any AI call
    with pytest.raises(ApiError) as e:
        await r.tap("maths_bio")
    assert e.value.status == 409 and e.value.code == "SESSION_PAUSED"
    assert e.value.details and e.value.details["view"]["step"]["kind"] == "distress"
    view = await r.svc.distress_resume(
        r.sid, client_seq=r.seq + 1, choice="continue", expires_at=view.expires_at
    )
    assert view.state == "CONVERSATION" and view.step.slot == "education.group"


async def test_ac60_self_harm_offers_only_later_and_continue_needs_a_fresh_get() -> None:
    r = make()
    await r.to_conversation()
    view = await r.type("i want to die")
    assert view.step.distress and view.step.distress.level == "self_harm"
    assert view.step.distress.choices == ["later"]
    exp = view.expires_at
    with pytest.raises(ApiError) as e:  # continue without the welcome-back GET
        await r.svc.distress_resume(r.sid, client_seq=r.seq + 1, choice="continue", expires_at=exp)
    assert e.value.status == 409 and e.value.code == "STATE_CONFLICT"
    me = await r.svc.me(r.sid, expires_at=exp)
    assert me.step.kind == "welcome_back"
    assert me.step.distress and "continue" in (me.step.distress.choices or [])
    view = await r.svc.distress_resume(
        r.sid, client_seq=r.seq + 1, choice="continue", expires_at=exp
    )
    assert view.state == "CONVERSATION" and view.step.slot == "education.group"
    paused = ConversationState(
        release="R1", state="PAUSED_DISTRESS", distress_level="stress", paused_from="CONVERSATION"
    )
    with pytest.raises(StartFresh):  # the session service makes the new session
        r.ctl.distress_resume(paused, "start_fresh")


async def test_ai_distress_flag_also_pauses() -> None:
    r = make()
    r.fake.script(c.UNDERSTAND, understand("answer", distress="stress"))
    await r.to_conversation()
    view = await r.type("everything is too much these days")
    assert view.state == "PAUSED_DISTRESS"


# ---------------------------------------------------------------- AI budget and failures


async def test_ac62_call_cap_reached_session_goes_tap_only() -> None:
    r = make(jobs=("word", "understand"))
    r.fake.script(c.WORD, fail(c.SKIPPED_BUDGET))
    view = await r.to_conversation()
    assert view.mode == "tap_only"
    assert (await r.state()).mode_reason == c.TAP_CAP
    assert view.step.wording_source == "standard" and view.step.allow_text is False


async def test_ac62_cap_counted_by_the_controller_too() -> None:
    r = make(jobs=("understand",), call_cap=3)
    r.fake.script(
        c.UNDERSTAND, understand("unclear"), understand("off_topic"), understand("unclear")
    )
    await r.to_conversation()
    await r.tap("maths_bio")
    await r.type("hmm")
    await r.type("cricket")
    view = await r.type("??")
    assert view.mode == "tap_only" and (await r.state()).mode_reason == c.TAP_CAP


async def test_ac63_ai_fails_twice_tap_only_with_standard_wording_and_finishable() -> None:
    r = make(jobs=("word", "understand"))
    r.fake.script(c.WORD, word("education.group", "Which group did you take in 12th?"))
    await r.to_conversation()
    r.fake.script(c.WORD, fail(c.TIMEOUT))  # the idea wording times out twice
    view = await r.tap("maths_bio")
    assert view.mode == "tap_only"
    assert (await r.state()).mode_reason == c.TAP_AI_FAILURES
    assert view.step.wording_source == "standard" and view.step.allow_text is False
    while view.state == "CONVERSATION":
        view = await r.tap(r.first_option())
    assert view.state == "CONFIRMATION"


async def test_tap_only_steps_never_repeat_an_option_value() -> None:
    """The idea slot already offers "Not sure yet": tap-only mode must not add a second not_sure."""
    r = make(jobs=("word", "understand"))
    r.fake.script(c.WORD, fail(c.SKIPPED_BUDGET))
    view = await r.to_conversation()
    assert view.mode == "tap_only"
    seen_idea = False
    while view.state == "CONVERSATION":
        vals = values(view)
        assert len(vals) == len(set(vals)), (view.step.slot, vals)
        seen_idea = seen_idea or view.step.slot == "idea"
        view = await r.tap(r.first_option())
    assert seen_idea


async def test_understand_failure_counts_as_unclear() -> None:
    r = make()
    r.fake.script(c.UNDERSTAND, fail(c.TIMEOUT))
    await r.to_conversation()
    view = await r.type("bio maths")
    assert view.step.slot == "education.group" and view.step.attempt == 1
    assert view.mode == "tap_only"


async def test_typed_answer_accepted_only_with_allowed_value_and_confidence() -> None:
    r = make()
    r.fake.script(
        c.UNDERSTAND,
        understand("answer", [("education.group", "maths_bio", 0.5)]),
        understand("answer", [("education.group", "astro_physics", 0.9)]),
    )
    await r.to_conversation()
    view = await r.type("bio maths i think")
    assert view.step.slot == "education.group" and view.step.attempt == 1
    view = await r.type("astro")
    assert view.step.attempt == 2 and view.step.allow_text is False
    r.fake.script(c.UNDERSTAND, understand("answer", [("education.group", "maths_bio", 0.9)]))
    r2 = make()
    r2.fake.script(c.UNDERSTAND, understand("answer", [("education.group", "maths_bio", 0.9)]))
    await r2.to_conversation()
    view = await r2.type("maths bio")
    assert view.step.slot == "idea"
    assert (await r2.state()).slots["education.group"].value == "maths_bio"


async def test_typed_idea_keeps_masked_text_and_asks_c4() -> None:
    r = make()
    r.fake.script(c.UNDERSTAND, understand("answer"))
    await r.to_conversation()
    await r.tap("maths_bio")
    view = await r.type("doctor, call me on 9876543210")
    st = await r.state()
    assert st.slots["idea"].value["text"] == "doctor, call me on [hidden]"
    assert view.step.slot == "education.marks_band"  # marks has priority over C4
    sent = r.fake.calls[-1].user["student_text"]
    assert "9876543210" not in sent


# ---------------------------------------------------------------- idempotency


async def test_replayed_client_seq_returns_the_stored_view_and_a_gap_is_409() -> None:
    r = make()
    await r.to_conversation()
    first = await r.tap("maths_bio")
    again = await r.svc.answer(
        r.sid, client_seq=r.seq, slot="education.group", input="tap", value="maths_bio",
        expires_at=first.expires_at,
    )  # fmt: skip
    assert again.replayed is True and again.step.slot == first.step.slot
    with pytest.raises(ApiError) as e:
        await r.svc.answer(
            r.sid, client_seq=r.seq + 5, slot="idea", input="tap", value=sl.NOT_SURE,
            expires_at=first.expires_at,
        )  # fmt: skip
    assert e.value.code == "SEQ_GAP"
