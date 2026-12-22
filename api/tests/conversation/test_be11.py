"""BE11 acceptance: multi-slot fill, contradictions, the confirmation round and "Other".

AC-12, AC-20, AC-24, AC-25 (tech spec §13.1), the FE4 review's summary-row requirements
(PR #54), and the prototype's §4e "Other" checks that belong to the conversation."""

from __future__ import annotations

from typing import Any

import pytest

from app.ai import contracts as c
from app.conversation import slots as sl
from app.matching import Alias, CareerMatcher
from app.safety.distress import DistressTerm
from app.safety.errors import ApiError
from app.safety.guardrails import GuardrailRules
from app.session.views import Step
from tests.conversation.rig import Rig, make, understand
from tests.matching.fakes import FakeMatchStore

pytestmark = pytest.mark.asyncio

CAREERS = {
    "CA_DOCTOR": "Doctor (MBBS)",
    "CA_VIDEO_EDITOR": "Video editor",
    "CA_DIGITAL_MARKETER": "Digital marketer",
    "CA_JOURNALIST": "Journalist",
}
ALIASES = [
    Alias("doctor", ("CA_DOCTOR",)),
    Alias("youtuber", ("CA_VIDEO_EDITOR", "CA_DIGITAL_MARKETER", "CA_JOURNALIST")),
]
QUIZ_STEP = Step(kind="quiz_item", item_id="IT01", text="Fix a broken fan")


def rig(**kw: Any) -> tuple[Rig, FakeMatchStore]:
    store = FakeMatchStore(dict(CAREERS), list(ALIASES))
    kw.setdefault("matcher", CareerMatcher(store))
    kw.setdefault("first_quiz_step", lambda: QUIZ_STEP)
    return make(**kw), store


async def answer_until_confirmation(r: Rig) -> None:
    view = r.view
    assert view is not None
    while view.state == "CONVERSATION":
        if view.step.kind == "clarifier":
            view = await r.tap("new")
        elif view.step.slot and view.step.slot.endswith(".other"):
            view = await r.skip()
        elif view.step.slot == "idea":
            view = await r.tap(sl.NOT_SURE)
        else:
            view = await r.tap(r.first_option())


# ---------------------------------------------------------------- multi-slot fill (FR-14)


async def test_ac12_typed_c1_fills_stage_group_and_idea() -> None:
    r, _ = rig()
    view = await r.start()
    assert view.step.allow_text is True
    r.fake.script(
        c.UNDERSTAND,
        understand("answer", [("stage", "studying_12th", 0.95),
                              ("education.group", "maths_bio", 0.9)]),
    )  # fmt: skip
    view = await r.type("12th, bio maths. I want to be a doctor")
    st = await r.state()
    assert st.stage == "studying_12th"
    assert st.slots["education.group"].value == "maths_bio"
    idea = st.slots["idea"].value
    assert idea["matched_career_ids"] == ["CA_DOCTOR"]
    assert view.step.kind == "clarity"  # not a question, not counted
    view = await r.skip()
    # C2 and C3 are never asked. QF-9 (upfront-qa, which wins) puts marks before C4.
    assert view.step.slot == "education.marks_band"
    assert view.progress.questions_used == 2
    view = await r.tap("75_90")
    assert view.step.slot == "idea.source"  # C4
    assert "education.group" not in r.shown and "idea" not in r.shown


async def test_c1_text_without_a_stage_is_unclear_then_tap_only() -> None:
    r, _ = rig()
    await r.start()
    r.fake.script(c.UNDERSTAND, understand("answer", []), understand("unclear"))
    view = await r.type("hello there")
    assert view.state == "NEW" and view.step.allow_text is True
    view = await r.type("hmm")
    assert view.step.allow_text is False  # stage is required: buttons from now on
    view = await r.tap("finished_12th")
    assert view.step.kind == "clarity"


async def test_one_answer_fills_several_slots_and_they_are_skipped() -> None:
    r, _ = rig()
    await r.to_conversation()
    await r.tap("commerce")
    await r.tap(sl.NOT_SURE)
    r.fake.script(
        c.UNDERSTAND,
        understand("answer", [("education.marks_band", "60_75", 0.9),
                              ("worries", ["marks", "competition"], 0.8),
                              ("constraints.earn_soon", "quickly", 0.5)]),  # below 0.7
    )  # fmt: skip
    view = await r.type("around 70, worried about marks and competition")
    st = await r.state()
    assert st.slots["worries"].value == ["marks", "competition"]
    assert st.slots["constraints.earn_soon"].status == "open"
    used = view.progress.questions_used
    await answer_until_confirmation(r)
    assert "worries" not in r.shown
    assert "constraints.earn_soon" in r.shown
    assert used <= 12


async def test_items_for_another_stage_are_ignored_and_unknown_slots_are_filled() -> None:
    r, _ = rig()
    await r.to_conversation()
    await r.tap("commerce")
    await r.tap(sl.NOT_SURE)
    await r.skip()  # marks → unknown
    assert "education.marks_band" in (await r.state()).unknown_slots
    r.fake.script(
        c.UNDERSTAND,
        understand("answer", [("subjects.liked", ["none"], 0.9),
                              ("placement.status", "applying", 0.9),  # stage 4 only
                              ("education.marks_band", "above_90", 0.9)]),
    )  # fmt: skip
    await r.type("none really, I am applying for jobs, I got 92")
    st = await r.state()
    assert "placement.status" not in st.slots or st.slots["placement.status"].status == "open"
    assert st.slots["education.marks_band"].value == "above_90"
    assert "education.marks_band" not in st.unknown_slots


# ---------------------------------------------------------------- contradictions (FR-16)


async def test_ac20_one_counted_clarifier_then_latest_wins_silently() -> None:
    r, _ = rig()
    await r.to_conversation()
    await r.tap("commerce")
    await r.tap(sl.NOT_SURE)
    view = r.view
    assert view is not None and view.step.slot == "education.marks_band"
    used = view.progress.questions_used
    r.fake.script(
        c.UNDERSTAND,
        understand("answer", [("education.marks_band", "75_90", 0.9),
                              ("education.group", "maths_bio", 0.9)]),
    )  # fmt: skip
    view = await r.type("about 80. I'm in maths bio")
    assert view.step.kind == "clarifier" and view.step.slot == "education.group"
    assert [o.value for o in view.step.options or []] == ["old", "new"]
    assert [o.label for o in view.step.options or []] == ["Commerce", "Maths–Biology"]
    assert view.progress.questions_used == used + 1  # the clarifier counts
    view = await r.tap("new")
    st = await r.state()
    assert st.slots["education.group"].value == "maths_bio"
    assert view.progress.questions_used == used + 2  # + the next question
    # The next contradiction of the same slot: saved without asking, highlighted.
    assert view.step.slot == "subjects.liked"
    r.fake.script(
        c.UNDERSTAND,
        understand("answer", [("subjects.liked", ["none"], 0.9),
                              ("education.group", "commerce", 0.9)]),
    )  # fmt: skip
    before = view.progress.questions_used
    view = await r.type("none of them, and actually I'm in commerce")
    assert view.step.kind == "question" and view.step.slot == "subjects.hard"
    st = await r.state()
    assert st.slots["education.group"].value == "commerce"
    assert st.slots["education.group"].highlighted is True
    assert view.progress.questions_used == before  # subjects.hard is part of the same question
    await answer_until_confirmation(r)
    row = next(x for x in r.view.step.summary or [] if x.slot == "education.group")  # type: ignore[union-attr]
    assert row.highlighted is True


async def test_clarifier_keep_old_and_skip_means_latest() -> None:
    r, _ = rig()
    await r.to_conversation()
    await r.tap("commerce")
    await r.tap(sl.NOT_SURE)
    r.fake.script(
        c.UNDERSTAND,
        understand("answer", [("education.marks_band", "75_90", 0.9),
                              ("education.group", "arts", 0.9)]),
    )  # fmt: skip
    view = await r.type("80, arts")
    assert view.step.kind == "clarifier" and view.step.allow_skip is False  # group is required
    with pytest.raises(ApiError):
        await r.skip()
    await r.tap("old")
    assert (await r.state()).slots["education.group"].value == "commerce"


async def test_no_clarifier_when_the_12_questions_are_used() -> None:
    r, _ = rig()
    await r.to_conversation()
    await r.tap("commerce")
    await r.tap(sl.NOT_SURE)
    st = await r.state()
    st.questions_used = 12
    stored = await r.store.load(r.sid)
    assert stored is not None
    stored.state = st
    await r.store.save(r.sid, stored, seq=None, response=None)
    r.fake.script(
        c.UNDERSTAND,
        understand("answer", [("education.marks_band", "75_90", 0.9),
                              ("education.group", "arts", 0.9)]),
    )  # fmt: skip
    view = await r.type("80, arts")
    assert view.state == "CONFIRMATION"
    st = await r.state()
    assert st.slots["education.group"].value == "arts" and st.slots["education.group"].highlighted


# ---------------------------------------------------------------- confirmation round (FR-20)


async def to_card(r: Rig, idea: str = "I want to be a youtuber") -> None:
    await r.to_conversation()
    await r.tap("maths_bio")
    r.fake.script(c.UNDERSTAND, understand("answer", []))
    await r.type(idea)
    await answer_until_confirmation(r)
    assert r.view is not None and r.view.step.kind == "confirmation"


async def test_ac24_alias_choices_appear_and_unmatched_idea_is_logged() -> None:
    r, store = rig()
    await to_card(r)
    step = r.view.step  # type: ignore[union-attr]
    assert [o.value for o in step.idea_choices or []] == [
        "CA_VIDEO_EDITOR", "CA_DIGITAL_MARKETER", "CA_JOURNALIST",
    ]  # fmt: skip
    row = next(x for x in step.summary or [] if x.slot == "idea")
    assert row.group == "your_idea"
    assert row.chips == ["youtuber"]  # the matched words, never the whole sentence
    assert "I want to be" not in row.value_label
    assert store.unmatched == []

    r2, store2 = rig()
    await to_card(r2, "space pirate")
    assert not r2.view.step.idea_choices  # type: ignore[union-attr]
    assert len(store2.unmatched) == 1
    assert "session" not in " ".join(map(str, store2.unmatched[0].keys()))
    row2 = next(x for x in r2.view.step.summary or [] if x.slot == "idea")  # type: ignore[union-attr]
    assert row2.chips == ["Your own idea"]


async def test_picking_an_idea_choice_or_none() -> None:
    r, _ = rig()
    await to_card(r)
    view = await r.confirm(idea="CA_DIGITAL_MARKETER")
    assert not view.step.idea_choices
    row = next(x for x in view.step.summary or [] if x.slot == "idea")
    assert row.chips == ["Digital marketer"]
    assert (await r.state()).slots["idea"].value["matched_career_ids"] == ["CA_DIGITAL_MARKETER"]
    with pytest.raises(ApiError):
        await r.confirm(idea="CA_DOCTOR")  # not offered (choices are closed now)

    r2, _ = rig()
    await to_card(r2)
    await r2.confirm(idea="none")
    assert (await r2.state()).slots["idea"].value["matched_career_ids"] == []


async def test_ac25_edits_not_counted_one_round_then_first_quiz_step() -> None:
    r, _ = rig()
    await to_card(r)
    used = r.view.progress.questions_used  # type: ignore[union-attr]
    view = await r.confirm(edits=[("education.group", "commerce")])
    view = await r.confirm(edits=[("worries", ["money_fees"])])
    assert view.progress.questions_used == used
    assert view.step.kind == "confirmation"
    calls = len(r.fake.calls)
    view = await r.confirm(done=True)
    assert len(r.fake.calls) == calls  # no AI in the round
    assert view.state == "QUIZ" and view.step == QUIZ_STEP
    assert view.progress.questions_used == used
    st = await r.state()
    assert st.profile_confirmed is True and st.slots["education.group"].value == "commerce"
    with pytest.raises(ApiError) as e:
        await r.confirm(done=True)  # no second summary
    assert e.value.status == 409 and e.value.code == "STATE_CONFLICT"


async def test_edits_are_validated_against_the_allowed_codes() -> None:
    r, _ = rig()
    await to_card(r)
    for bad in [("education.group", "physics"), ("worries", ["marks", "x"]),
                ("idea", "CA_DOCTOR"), ("no.such.slot", "1"),
                ("worries", ["marks", "money_fees", "competition"])]:  # fmt: skip
        with pytest.raises(ApiError) as e:
            await r.confirm(edits=[bad])
        assert e.value.status == 422


async def test_summary_rows_carry_group_chips_values_multi_and_max_select() -> None:
    r, _ = rig()
    await to_card(r)
    rows = {x.slot: x for x in r.view.step.summary or []}  # type: ignore[union-attr]
    g = rows["education.group"]
    assert (g.group, g.values, g.multi, g.max_select, g.chips) == (
        "about_you", ["maths_bio"], False, 1, ["Maths–Biology"],
    )  # fmt: skip
    assert g.editable and g.options and "other" in [o.value for o in g.options]
    w = rows["worries"]
    assert w.group == "your_plans" and w.multi is True and w.max_select == 2
    assert w.values == [o for o in w.values or []] and w.chips
    assert rows["idea"].editable is False  # changed through idea_choices


async def test_subject_options_leave_out_the_other_lists_picks() -> None:
    def kb(slot: str, stage: str, profile: Any) -> list[Any]:
        from app.session.views import Option

        return [Option(value=v, label=v.title()) for v in ("maths", "physics", "biology", "none")]

    from app.conversation.slots import Catalogue

    r, _ = rig()
    r.ctl.catalogue = Catalogue(kb_options=kb)
    await r.to_conversation()
    await r.tap("maths_bio")
    await r.tap(sl.NOT_SURE)
    await r.tap("75_90")
    view = await r.tap(["maths"])  # liked
    assert view.step.slot == "subjects.hard"
    assert "maths" not in [o.value for o in view.step.options or []]
    with pytest.raises(ApiError):
        await r.tap(["maths"])
    await r.tap(["physics"])
    await answer_until_confirmation(r)
    rows = {x.slot: x for x in r.view.step.summary or []}  # type: ignore[union-attr]
    assert "physics" not in [o.value for o in rows["subjects.liked"].options or []]
    assert "maths" not in [o.value for o in rows["subjects.hard"].options or []]
    view = await r.confirm(edits=[("subjects.liked", ["biology"])])  # rebuilt on every edit
    rows = {x.slot: x for x in view.step.summary or []}
    assert "biology" not in [o.value for o in rows["subjects.hard"].options or []]
    assert "maths" in [o.value for o in rows["subjects.hard"].options or []]


async def test_resume_on_the_card_shows_the_same_card() -> None:
    r, _ = rig()
    await to_card(r)
    before = r.view.step  # type: ignore[union-attr]
    again = await r.svc.me(r.sid, expires_at=r.view.expires_at)  # type: ignore[union-attr]
    assert again.step == before


# ---------------------------------------------------------------- "Other" (§4e, P1)


async def other_group(r: Rig, words: str) -> Any:
    await r.to_conversation()
    view = await r.tap("other")
    assert view.step.slot == "education.group.other" and view.step.allow_skip is True
    assert view.step.allow_text is True
    assert view.progress.questions_used == 2  # the text box is not counted
    return await r.type(words)


async def test_nearest_group_offer_for_maths_physics_chemistry_then_confirmed() -> None:
    r, _ = rig()
    view = await other_group(r, "maths physics chemistry")
    assert view.step.kind == "clarifier" and view.step.slot == "education.group"
    assert [o.value for o in view.step.options or []] == ["maths_bio", "maths_cs", "other"]
    assert "nearest groups are Maths–Biology and Maths–Computer Science" in str(view.step.text)
    st = await r.state()
    assert st.slots["education.group"].value == "other"  # never silent: nothing changed yet
    view = await r.tap("maths_cs")
    st = await r.state()
    assert st.slots["education.group"].value == "maths_cs"
    assert st.slots["education.group"].other_words is None
    assert view.step.slot == "idea" and view.progress.questions_used == 3


async def test_engineering_careers_are_eligible_after_confirming_the_maths_group() -> None:
    from app.builder import KbView
    from app.builder.core import eligible
    from tests.builder.conftest import load_snapshot

    kb = KbView.of(load_snapshot())
    eng = [kb.careers[i] for i in ("CA_MECH_ENG", "CA_CIVIL_ENG") if i in kb.careers]
    assert eng
    r, _ = rig()
    await other_group(r, "maths physics chemistry")
    await r.tap("maths_cs")
    group = (await r.state()).slots["education.group"].value
    assert all(eligible(c, group) for c in eng)
    assert not any(eligible(c, "other") for c in eng)


async def test_none_of_these_keeps_other_with_the_words() -> None:
    r, _ = rig()
    view = await other_group(r, "maths physics chemistry")
    view = await r.tap("other")
    st = await r.state()
    assert st.slots["education.group"].value == "other"
    assert st.slots["education.group"].other_words == "maths physics chemistry"
    assert any("keep it as Other" in m.text for m in view.messages or [])
    await r.tap(sl.NOT_SURE)
    await answer_until_confirmation(r)
    row = next(x for x in r.view.step.summary or [] if x.slot == "education.group")  # type: ignore[union-attr]
    assert row.chips == ["maths physics chemistry"] and row.values == ["other"]
    # An edit that keeps Other keeps the words; About you gets them through the profile.
    view = await r.confirm(edits=[("worries", ["marks"])])
    assert (await r.state()).profile_doc()["other_words"] == {
        "education.group": "maths physics chemistry"
    }


async def test_a_rule_match_is_offered_as_yes_or_no() -> None:
    r, _ = rig()
    view = await other_group(r, "PCMB")
    assert view.step.text == "That sounds like Maths–Biology. Is that right?"
    assert [(o.value, o.label) for o in view.step.options or []] == [
        ("maths_bio", "Yes"), ("other", "No"),
    ]  # fmt: skip
    await r.tap("maths_bio")
    assert (await r.state()).slots["education.group"].value == "maths_bio"


async def test_no_match_keeps_other_and_says_so() -> None:
    r, _ = rig()
    view = await other_group(r, "home science")
    assert view.step.slot == "idea"
    assert [m.text for m in view.messages or []] == [
        "Thanks. I will keep it as Other, with your words, and show them in your report."
    ]
    st = await r.state()
    assert st.slots["education.group"].value == "other"
    assert st.slots["education.group"].other_words == "home science"


async def test_skip_on_the_text_box_keeps_other_without_words() -> None:
    r, _ = rig()
    await r.to_conversation()
    await r.tap("other")
    view = await r.skip()
    assert view.step.slot == "idea"
    assert (await r.state()).slots["education.group"].other_words is None


async def test_exams_worries_and_seat_open_a_text_box_with_skip() -> None:
    r, _ = rig()
    await r.to_conversation("finished_12th")
    await r.tap("commerce")
    await r.tap(sl.NOT_SURE)
    view = r.view
    assert view is not None
    words = {"exams.written": "ABC entrance", "worries": "my sister’s wedding",
             "admission.status": "B.Sc Physics"}  # fmt: skip
    while view.state == "CONVERSATION":
        slot = str(view.step.slot)
        if slot.endswith(".other"):
            base = slot.removesuffix(".other")
            assert view.step.allow_skip is True and view.step.text
            view = await r.type(words[base])
            assert any(m.text == "Thanks. I have noted it." for m in view.messages or [])
        elif slot in ("exams.written", "worries"):
            view = await r.tap(["other"])
        elif slot == "admission.status":
            view = await r.tap("got_seat")
        else:
            view = await r.tap(r.first_option())
    st = await r.state()
    assert st.profile_doc()["other_words"] == words
    rows = {x.slot: x for x in view.step.summary or []}
    assert rows["worries"].chips == ["my sister’s wedding"]
    assert rows["admission.status"].chips == ["B.Sc Physics"]


async def test_a_banned_phrase_typed_in_other_is_not_kept_or_repeated() -> None:
    r, _ = rig(rules=GuardrailRules(banned_phrases=("guaranteed job",)))
    view = await other_group(r, "something with a guaranteed job")
    assert [m.text for m in view.messages or []] == ["Thanks. I will keep it as it is."]
    st = await r.state()
    assert st.slots["education.group"].value == "other"
    assert st.slots["education.group"].other_words is None
    await r.tap(sl.NOT_SURE)
    await answer_until_confirmation(r)
    assert "guaranteed" not in r.view.model_dump_json()  # type: ignore[union-attr]


async def test_distress_typed_in_other_pauses_and_returns_to_the_box() -> None:
    r, _ = rig(distress_terms=(DistressTerm("so stressed", "stress"),))
    view = await other_group(r, "I am so stressed")
    assert view.state == "PAUSED_DISTRESS"
    assert len(r.store.distress_flags) == 1
    view = await r.svc.distress_resume(
        r.sid, client_seq=r.seq + 1, choice="continue", expires_at=view.expires_at
    )
    r.seq += 1
    r.view = view
    assert view.step.slot == "education.group.other"


async def test_other_text_box_is_not_offered_after_the_clock_switch() -> None:
    r, _ = rig()
    await r.to_conversation()
    r.clock.move(minutes=6, seconds=5)
    view = await r.tap("other")
    assert view.mode == "tap_only"
    assert view.step.slot == "idea"  # kept as Other, no typing (the clock's promise)


async def test_not_sure_idea_row_shows_the_student_label_not_the_code() -> None:
    r, _ = rig()
    await r.to_conversation()
    await r.tap("maths_bio")
    view = await r.tap(sl.NOT_SURE)  # C3 "Not sure yet"
    while view.state == "CONVERSATION":
        view = await r.tap(r.first_option())
    rows = {x.slot: x for x in view.step.summary or []}  # type: ignore[union-attr]
    assert rows["idea"].chips == ["Not sure yet"]
    assert rows["idea"].value_label == "Not sure yet"
    for row in rows.values():
        assert "not_sure" not in [*(row.chips or []), row.value_label]
