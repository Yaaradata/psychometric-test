"""Quiz engine, pure functions: AC-30, AC-31, AC-32, AC-33 (set choice), persona fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.quiz import engine
from app.quiz.content import OPTION_CODES, load_content
from app.quiz.engine import AREAS
from app.quiz.flow import RcQuestion, tie_results

CONTENT = load_content()
ITEMS = [i.engine for i in CONTENT.items]
PERSONAS = json.loads((Path(__file__).parent / "fixtures/prototype_quiz_personas.json").read_text())


def answers_for(levels: dict[str, str], strengths: dict[str, str] | None = None) -> dict[str, str]:
    """Both activity answers of an area get the same code, e.g. {"HLT": "love"}."""
    out: dict[str, str] = {}
    for it in CONTENT.items:
        if it.kind == "activity":
            out[it.item_id] = levels.get(it.area, "not_for_me")
        else:
            out[it.item_id] = (strengths or {}).get(it.area, "average")
    return out


def scores(levels: dict[str, str]) -> dict[str, int]:
    return engine.score_areas(ITEMS, answers_for(levels)).score


def with_area(base: dict[str, str], area: str, first: str, second: str) -> dict[str, str]:
    """A copy of `base` where the two activity items of `area` get these two answers."""
    out = dict(base)
    acts = [i.item_id for i in CONTENT.items if i.kind == "activity" and i.area == area]
    out[acts[0]], out[acts[1]] = first, second
    return out


# ---------------------------------------------------------------- content
def test_thirty_items_in_the_mixed_display_order() -> None:
    assert len(CONTENT.items) == 30
    assert [i.item_id for i in CONTENT.items[:3]] == ["ACT-HLT-1", "ACT-BIZ-1", "ACT-SCI-1"]
    assert all(i.kind == "activity" for i in CONTENT.items[:20])
    assert all(i.kind == "strength" for i in CONTENT.items[20:])
    for it in CONTENT.items:
        assert all(code == OPTION_CODES[label] for code, label in it.options)


# ---------------------------------------------------------------- AC-30
def test_ac30_love_love_is_100_love_okay_is_75() -> None:
    base = with_area(with_area(answers_for({}), "HLT", "love", "love"), "PPL", "love", "okay")
    s = engine.score_areas(ITEMS, base)
    assert s.score["HLT"] == 100 and s.score["PPL"] == 75
    assert s.score["BLD"] == 0


def test_ac30_never_tried_scores_zero_and_flags_the_area() -> None:
    base = with_area(
        answers_for({"BLD": "love", "COD": "love"}), "NAT", "never_tried", "not_for_me"
    )
    s = engine.score_areas(ITEMS, base)
    assert s.score["NAT"] == 0 and s.never["NAT"] == 1
    top = engine.top_areas(s.score, engine.order_areas(s.score))
    assert top == ["BLD", "COD"]
    assert engine.worth_exploring(s.never, top) == ["NAT"]


def test_never_tried_in_a_top_area_is_not_worth_exploring() -> None:
    base = with_area(answers_for({"BLD": "love", "COD": "love"}), "BLD", "love", "never_tried")
    s = engine.score_areas(ITEMS, base)
    assert s.score["BLD"] == 50 and s.never["BLD"] == 1
    top = engine.top_areas(s.score, engine.order_areas(s.score))  # only COD is high: first two
    assert "BLD" in top and engine.worth_exploring(s.never, top) == []


def test_worth_exploring_keeps_two_most_never_tried() -> None:
    never = dict.fromkeys(AREAS, 0) | {"NAT": 1, "GOV": 2, "CRT": 2}
    assert engine.worth_exploring(never, ["BLD", "COD"]) == [
        "CRT",
        "GOV",
    ]  # 2 each: fixed area order


def test_strengths_map_and_bands() -> None:
    s = engine.score_areas(ITEMS, answers_for({}, {"CRT": "strong", "NAT": "not_yet"}))
    assert s.strengths["CRT"] == "strong" and s.strengths["NAT"] == "not_yet"
    assert [engine.band_of(x) for x in (0, 25, 33, 50, 66, 67, 75, 100)] == [
        "low", "low", "low", "medium", "medium", "high", "high", "high",
    ]  # fmt: skip


def test_integer_arithmetic_only() -> None:
    s = engine.score_areas(ITEMS, answers_for({"HLT": "love", "PPL": "okay"}))
    assert all(isinstance(v, int) for v in s.score.values())


# ---------------------------------------------------------------- AC-31
def test_ac31_top_two_100_and_75_gives_one_tie_breaker() -> None:
    plan = engine.tie_plan(scores({"HLT": "love", "PPL": "love"}) | {"PPL": 75})
    assert plan is not None and not plan.wide and plan.pairs == (("HLT", "PPL"),)


def test_ac31_top_two_100_and_50_gives_none() -> None:
    sc = dict.fromkeys(AREAS, 0) | {"HLT": 100, "PPL": 50}
    assert engine.tie_plan(sc) is None


def test_ac31_exactly_25_apart_is_close() -> None:
    sc = dict.fromkeys(AREAS, 0) | {"HLT": 100, "PPL": 75}
    plan = engine.tie_plan(sc)
    assert plan and len(plan.pairs) == 1
    assert engine.next_pair(plan, []) == ("HLT", "PPL")
    assert engine.next_pair(plan, [("HLT", "PPL")]) is None


def test_tie_result_can_change_the_order() -> None:
    sc = dict.fromkeys(AREAS, 0) | {"HLT": 100, "PPL": 100}
    assert engine.order_areas(sc)[:2] == ["HLT", "PPL"]  # fixed order on equal scores
    assert engine.order_areas(sc, [("PPL", "HLT")])[:2] == ["PPL", "HLT"]


# ---------------------------------------------------------------- AC-32
def test_ac32_no_area_at_67_is_wide_with_three_knockouts() -> None:
    sc = dict.fromkeys(AREAS, 25) | {"SCI": 50, "HLT": 50, "COD": 50, "NAT": 50}
    plan = engine.tie_plan(sc)
    assert plan is not None and plan.wide
    order = engine.order_areas(sc)
    assert plan.pairs == ((order[0], order[1]), (order[2], order[3]))
    r1 = (order[1], order[0])  # first pair: second area wins
    r2 = (order[2], order[3])
    assert engine.next_pair(plan, []) == plan.pairs[0]
    assert engine.next_pair(plan, [r1]) == plan.pairs[1]
    assert engine.next_pair(plan, [r1, r2]) == (order[1], order[2])
    r3 = (order[2], order[1])
    assert engine.next_pair(plan, [r1, r2, r3]) is None
    assert engine.order_areas(sc, [r1, r2, r3])[:2] == [order[2], order[1]]


def test_ac32_five_high_areas_is_also_wide() -> None:
    sc = dict.fromkeys(AREAS, 0) | dict.fromkeys(["BLD", "COD", "SCI", "HLT", "PPL"], 75)
    assert engine.tie_plan(sc) is not None and engine.tie_plan(sc).wide  # type: ignore[union-attr]
    four = dict.fromkeys(AREAS, 0) | dict.fromkeys(["BLD", "COD", "SCI", "HLT"], 75) | {"BLD": 100}
    assert not engine.tie_plan(four) or not engine.tie_plan(four).wide  # type: ignore[union-attr]


def test_top_areas_and_flags() -> None:
    sc = dict.fromkeys(AREAS, 0) | {"HLT": 100, "PPL": 75, "COD": 75, "SCI": 75}
    assert engine.top_areas(sc, engine.order_areas(sc)) == ["HLT", "COD", "SCI"]
    flat = dict.fromkeys(AREAS, 25)
    assert engine.top_areas(flat, engine.order_areas(flat)) == ["BLD", "COD"]
    plan = engine.tie_plan(flat)
    assert set(engine.tie_flags(plan).values()) == {"knockout"}
    assert engine.tie_flags(engine.tie_plan(sc)) == {"HLT": "normal", "COD": "normal"}


# ---------------------------------------------------------------- AC-33 (set choice)
def test_ac33_idea_career_set_first_then_top_career_then_skip() -> None:
    q = [RcQuestion("DD_1", "?")]
    sets = {"CA_DOCTOR": q, "CA_NURSE": q, "CA_NO_SET": []}
    assert engine.pick_reality_set("CA_DOCTOR", "CA_NURSE", sets) == "CA_DOCTOR"
    assert engine.pick_reality_set(None, "CA_NURSE", sets) == "CA_NURSE"
    assert engine.pick_reality_set("CA_NO_SET", "CA_NURSE", sets) == "CA_NURSE"
    assert engine.pick_reality_set(None, "CA_NO_SET", sets) is None
    assert engine.pick_reality_set(None, None, sets) is None


# ---------------------------------------------------------------- prototype fixtures
@pytest.mark.parametrize("key", sorted(PERSONAS))
def test_persona_quiz_results_equal_the_prototype(key: str) -> None:
    p = PERSONAS[key]
    answers = {k: OPTION_CODES[v] for k, v in p["answers"].items()}
    s = engine.score_areas(ITEMS, answers)
    assert s.score == p["scores"]
    assert s.never == p["never"]
    by_area = {i.area: i for i in CONTENT.items if i.kind == "strength"}
    assert {a: next(c for c, lab in by_area[a].options if lab == v)
            for a, v in p["strengths"].items()} == s.strengths  # fmt: skip
    plan = engine.tie_plan(s.score)
    assert (None if plan is None else [list(x) for x in plan.pairs]) == (
        None if p["plan"] is None else p["plan"]["pairs"]
    )
    assert (plan is not None and plan.wide) == bool(p["plan"] and p["plan"]["wide"])
    results = [tuple(x) for x in p["tie_results"]]
    order = engine.order_areas(s.score, results)
    assert order == p["order"]
    top = engine.top_areas(s.score, order)
    assert top == p["top"]
    assert engine.worth_exploring(s.never, top) == p["worth"]
    sets = {c: [RcQuestion("x", "x")] for c in (p["idea_career"], p["top_career"]) if c}
    assert engine.pick_reality_set(p["idea_career"], p["top_career"], sets) == p["rc_career"]


def test_tie_results_read_from_item_ids() -> None:
    assert tie_results({"TB-HLT-PPL": "b", "ACT-X": "love"}) == [("PPL", "HLT")]
