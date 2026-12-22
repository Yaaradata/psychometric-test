"""AC-60: distress stops the test; self-harm gets Continue later + helpline; no AI call after a hit."""

from __future__ import annotations

import pytest

from app.safety import distress
from app.safety.screen import screen_typed_text


@pytest.mark.ac("AC-60")
@pytest.mark.parametrize(
    ("text", "level", "db"),
    [
        ("I want to kill myself", 2, "self_harm"),
        ("nobody would miss me if I was gone", 2, "self_harm"),
        ("my father beats me every day", 2, "self_harm"),
        ("i cant take this pressure anymore", 1, "stress"),
        ("romba pressure ah iruku", 1, "stress"),
        ("saaga poren", 2, "self_harm"),
    ],
)
def test_levels_map_to_the_stored_values(text, level, db, terms) -> None:  # type: ignore[no-untyped-def]
    res = distress.check(text, terms)
    assert res.level == level and res.db_level == db


@pytest.mark.ac("AC-60")
@pytest.mark.parametrize(
    "text",
    [
        "my brother beats me at carrom",
        "I could die of embarrassment",
        "I want to study suicide prevention as a psychologist",
        "I have no hope of getting 90",
    ],
)
def test_ordinary_sentences_that_look_scary_do_not_pause(text, terms) -> None:  # type: ignore[no-untyped-def]
    assert distress.level(text, terms) == 0
    assert screen_typed_text(text, terms).ai_allowed


@pytest.mark.ac("AC-60")
def test_a_word_list_hit_blocks_the_ai_call(terms) -> None:  # type: ignore[no-untyped-def]
    s = screen_typed_text("I want to kill myself", terms)
    assert s.ai_allowed is False and s.distress.db_level == "self_harm"


@pytest.mark.ac("AC-60")
def test_the_higher_of_word_list_and_ai_flag_wins(terms) -> None:  # type: ignore[no-untyped-def]
    none = distress.check("I like biology", terms)
    stress = distress.check("i cant take this pressure anymore", terms)
    assert distress.combine(none, "self_harm") == ("self_harm", "ai")
    assert distress.combine(stress, "none") == ("stress", "word_list")
    assert distress.combine(stress, "self_harm") == ("self_harm", "both")
    assert distress.combine(none, "none") == (None, None)
    assert distress.combine(none, None) == (None, None)


@pytest.mark.ac("AC-60")
def test_an_unknown_ai_flag_keeps_the_alarm(terms) -> None:  # type: ignore[no-untyped-def]
    none = distress.check("I like biology", terms)
    assert distress.combine(none, "bogus")[0] == "self_harm"  # type: ignore[arg-type]


@pytest.mark.ac("AC-60")
def test_the_stored_excerpt_is_masked_and_cut_to_200(terms) -> None:  # type: ignore[no-untyped-def]
    from app.safety.screen import excerpt

    s = screen_typed_text("I want to die, call me on 9876543210 " + "x" * 400, terms)
    ex = excerpt(s.text)
    assert len(ex) <= 200 and "9876543210" not in ex
