"""The written group rules and the nearest-group offer, ported from prototype run_tests.js §4e
(case for case, labels mapped to codes)."""

from __future__ import annotations

import pytest

from app.conversation.other import match_group, nearest_groups, opens_text, pick_subjects

MB, MC, PS = "maths_bio", "maths_cs", "pure_sci_bio"

CASES: list[tuple[str, str | None]] = [
    ("Physics, Chemistry, Biology and Maths", MB), ("bio maths", MB), ("PCMB", MB),
    ("maths biology", MB), ("Physics Chemistry Maths Biology", MB),
    ("Physics, Chemistry and Biology", PS), ("pure science", PS), ("PCB", PS),
    ("Botany and Zoology", PS), ("physics chemistry botany zoology", PS),
    ("biology, chemistry", PS),
    ("Maths with Computer Science", MC), ("computer science group", MC), ("CS", MC),
    ("maths cs", MC), ("PCMC", MC),
    ("Accountancy", "commerce"), ("commerce with computer applications", "commerce"),
    ("Accountancy, Commerce, Economics, Business Maths", "commerce"),
    ("vocational", "vocational"), ("nursing", "vocational"), ("agriculture", "vocational"),
    ("Accounting and Auditing", "vocational"), ("ITI", "vocational"),
    ("history, geography", "arts"), ("humanities", "arts"),
    ("home science", None), ("", None), ("science", None), ("biology", None),
    ("physics, chemistry, biology, computer science", None), ("music", None),
    # Not in the prototype: a subject the student did NOT study never counts.
    ("biology with computer science no maths", PS), ("Biology without Maths", PS),
    ("bio, cs (not maths)", PS), ("computer science without maths", None),
    ("I didn't take maths, only biology", PS), ("commerce no maths", "commerce"),
]  # fmt: skip


@pytest.mark.parametrize(("text", "want"), CASES)
def test_match_group(text: str, want: str | None) -> None:
    assert match_group(text) == want


def test_maths_physics_chemistry_matches_no_single_group() -> None:
    assert match_group("maths physics chemistry") is None


def test_nearest_offers_both_maths_groups_on_a_tie() -> None:
    assert nearest_groups("maths physics chemistry") == [MB, MC]


def test_nearest_offers_one_clear_winner_alone() -> None:
    assert nearest_groups("physics, chemistry, maths, biology, economics") == [MB]


@pytest.mark.parametrize("text", ["home science", "music", "biology", "physics", ""])
def test_nearest_offers_nothing_for_fewer_than_two_subjects(text: str) -> None:
    assert nearest_groups(text) == []


def test_nearest_three_way_tie_offers_nothing() -> None:
    assert nearest_groups("physics chemistry") == []


def test_nearest_only_offers_real_groups() -> None:
    assert all(g == "arts" for g in nearest_groups("history economics"))


def test_nearest_never_offers_a_group_with_a_left_out_subject() -> None:
    assert nearest_groups("physics chemistry computer science no maths") == [PS]
    assert nearest_groups("maths physics chemistry no biology") == [MC]


def test_pick_subjects_splits_studied_and_left_out() -> None:
    known = ["Maths", "Biology", "Computer Science", "Business Maths", "Tamil", "Basic Maths"]
    assert pick_subjects("biology with computer science no maths", known) == (
        ["Biology", "Computer Science"], ["Maths", "Business Maths", "Basic Maths"],
    )  # fmt: skip
    assert pick_subjects("business maths and tamil", known) == (["Business Maths", "Tamil"], [])
    assert pick_subjects("", known) == ([], [])


def test_which_answers_open_the_text_box() -> None:
    assert opens_text("education.group", "other")
    assert opens_text("worries", ["marks", "other"])
    assert opens_text("exams.planned", ["other"])
    assert opens_text("admission.status", "got_seat")
    assert not opens_text("admission.status", "applied")
    assert not opens_text("worries", ["marks"])
    assert not opens_text("constraints.earn_soon", "other")
