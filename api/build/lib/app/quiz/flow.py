"""Which step comes next, from the answers so far. Pure.

Order: 30 items (display_order) -> tie-breakers (0, 1, or knockout 3) -> reality check (up to 6
Yes / Not sure / No questions, or skipped) -> BUILDING. Everything is recomputed from the stored
answers, so a resume or a replay needs no extra state.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.quiz import engine
from app.quiz.content import QuizContent

RC_MAX_QUESTIONS = 6
TIE_PREFIX = "TB-"


@dataclass(frozen=True)
class RcQuestion:
    question_id: str
    text: str


@dataclass(frozen=True)
class Next:
    kind: Literal["quiz_item", "tie_breaker", "reality_check", "done"]
    item_id: str | None = None
    pair: tuple[str, str] | None = None  # tie_breaker: value 'a' picks pair[0], 'b' pair[1]
    career_id: str | None = None
    text: str | None = None


def tie_item_id(pair: tuple[str, str]) -> str:
    return f"{TIE_PREFIX}{pair[0]}-{pair[1]}"


def tie_results(answers: Mapping[str, str]) -> list[tuple[str, str]]:
    """(winner, loser) per answered tie-breaker, in the order asked."""
    out: list[tuple[str, str]] = []
    for item_id, value in answers.items():  # dict keeps insertion = answered order
        if item_id.startswith(TIE_PREFIX):
            a, b = item_id.removeprefix(TIE_PREFIX).split("-")
            out.append((a, b) if value == "a" else (b, a))
    return out


def next_step(
    content: QuizContent,
    answers: Mapping[str, str],
    *,
    idea_career: str | None,
    top_career: str | None,
    rc_sets: Mapping[str, Sequence[RcQuestion]],
) -> Next:
    """`rc_sets` needs only the idea and top careers. `top_career` is the top-ranked career once
    tie-breaks are in (the caller asks the matching module); None skips that fallback."""
    for it in content.items:
        if it.item_id not in answers:
            return Next("quiz_item", item_id=it.item_id)
    scores = engine.score_areas([i.engine for i in content.items], answers).score
    plan = engine.tie_plan(scores)
    results = tie_results(answers)
    pair = engine.next_pair(plan, results) if plan else None
    if pair:
        return Next("tie_breaker", item_id=tie_item_id(pair), pair=pair)
    career = engine.pick_reality_set(idea_career, top_career, rc_sets)
    if career:
        for q in rc_sets[career][:RC_MAX_QUESTIONS]:
            if q.question_id not in answers:
                return Next("reality_check", item_id=q.question_id, career_id=career, text=q.text)
    return Next("done")
