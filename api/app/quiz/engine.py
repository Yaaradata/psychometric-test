"""Pure quiz functions (tech spec §6.3). No I/O, no floats, no clock.

Scores: each area has two activity items (Love it 2, Okay 1, Not for me 0, Never tried 0), so an
area's raw points are 0..4 and its score is `raw * 100 // max` = 0, 25, 50, 75 or 100. Strength
items do not score; they feed the strengths map. These rules mirror `scoresOf`, `areaOrder`,
`tbPlan`, `topAreas`, `worthOf` and `rcSet` in prototype/index.html (tests compare them).

Bands (stored in interest_score.band): high >= 67, low <= 33, otherwise medium.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

AREAS: tuple[str, ...] = ("BLD", "COD", "SCI", "HLT", "PPL", "CRT", "BIZ", "NUM", "GOV", "NAT")
ACTIVITY_POINTS: Mapping[str, int] = {"love": 2, "okay": 1, "not_for_me": 0, "never_tried": 0}
STRENGTH_VALUES = ("strong", "average", "not_yet")
MAX_ACTIVITY_POINTS = 2

HIGH_FROM = 67  # score >= 67 is a high area
LOW_TO = 33  # score <= 33 is a low area
CLOSE_GAP = 25  # top two within 25 points -> one tie-breaker
WIDE_HIGH_COUNT = 5  # this many high areas (or none) -> "Your interests are wide"
MAX_TOP = 3
MAX_WORTH = 2

Band = Literal["high", "medium", "low"]


@dataclass(frozen=True)
class Item:
    item_id: str
    kind: Literal["activity", "strength"]
    area: str


@dataclass(frozen=True)
class Scores:
    raw: dict[str, int]
    max: dict[str, int]
    score: dict[str, int]
    never: dict[str, int]  # "Never tried" count per area
    strengths: dict[str, str]  # area -> strong | average | not_yet (answered ones only)


@dataclass(frozen=True)
class TiePlan:
    wide: bool  # knockout: "Your interests are wide"
    pairs: tuple[tuple[str, str], ...]  # the first one or two pairs; a wide plan adds a final


def score_areas(items: Sequence[Item], answers: Mapping[str, str]) -> Scores:
    """Scores from the answers so far (unanswered items add nothing but still count in max)."""
    raw = dict.fromkeys(AREAS, 0)
    top = dict.fromkeys(AREAS, 0)
    never = dict.fromkeys(AREAS, 0)
    strengths: dict[str, str] = {}
    for it in items:
        if it.kind == "activity":
            top[it.area] += MAX_ACTIVITY_POINTS
        value = answers.get(it.item_id)
        if value is None:
            continue
        if it.kind == "activity":
            raw[it.area] += ACTIVITY_POINTS[value]
            never[it.area] += value == "never_tried"
        else:
            strengths[it.area] = value
    score = {a: (raw[a] * 100 // top[a]) if top[a] else 0 for a in AREAS}
    return Scores(raw, top, score, never, strengths)


def band_of(score: int) -> Band:
    return "high" if score >= HIGH_FROM else "low" if score <= LOW_TO else "medium"


def order_areas(score: Mapping[str, int], tie_results: Sequence[tuple[str, str]] = ()) -> list[str]:
    """Areas best first. Equal scores keep the fixed area order. A tie-breaker result is
    (winner, loser): it swaps the two when the loser ranked above. With three results (knockout)
    the last one decides first place: its winner first, its loser second."""
    order = sorted(AREAS, key=lambda a: (-score[a], AREAS.index(a)))
    if len(tie_results) == 3:
        winner, loser = tie_results[2]
        return [winner, loser, *(a for a in order if a not in (winner, loser))]
    for winner, loser in tie_results:
        i, j = order.index(winner), order.index(loser)
        if i > j:
            order[j], order[i] = winner, loser
    return order


def tie_plan(score: Mapping[str, int]) -> TiePlan | None:
    """Which tie-breakers to ask, or None. Wide: no area >= 67, or five or more: two pairs
    (1st v 2nd, 3rd v 4th), then the two winners (the third, built by `next_pair`)."""
    order = order_areas(score)
    high = sum(1 for a in AREAS if score[a] >= HIGH_FROM)
    if score[order[0]] < HIGH_FROM or high >= WIDE_HIGH_COUNT:
        return TiePlan(True, ((order[0], order[1]), (order[2], order[3])))
    if score[order[0]] - score[order[1]] <= CLOSE_GAP:
        return TiePlan(False, ((order[0], order[1]),))
    return None


def next_pair(plan: TiePlan, results: Sequence[tuple[str, str]]) -> tuple[str, str] | None:
    """The next tie-breaker pair, or None when all are answered."""
    if len(results) < len(plan.pairs):
        return plan.pairs[len(results)]
    if plan.wide and len(results) == 2:
        return (results[0][0], results[1][0])
    return None


def top_areas(score: Mapping[str, int], order: Sequence[str]) -> list[str]:
    """Up to three high areas; when fewer than two are high, the first two in rank order."""
    high = [a for a in order if score[a] >= HIGH_FROM][:MAX_TOP]
    return high if len(high) >= 2 else list(order[:2])


def worth_exploring(never: Mapping[str, int], top: Sequence[str]) -> list[str]:
    """Areas with a Never tried, outside the top, most Never tried first; two at most."""
    found = [a for a in AREAS if never[a] >= 1 and a not in top]
    found.sort(key=lambda a: (-never[a], AREAS.index(a)))
    return found[:MAX_WORTH]


def tie_flags(plan: TiePlan | None) -> dict[str, str]:
    """interest_score.tie_break per area in the plan: 'normal' (one pair) or 'knockout' (wide).
    The third knockout pair holds only winners of the first two, so it adds no area."""
    if plan is None:
        return {}
    kind = "knockout" if plan.wide else "normal"
    return dict.fromkeys((a for pair in plan.pairs for a in pair), kind)


def pick_reality_set(
    idea_career_id: str | None,
    top_career_id: str | None,
    sets: Mapping[str, Sequence[object]],
) -> str | None:
    """The career whose reality-check set is asked: the student's idea career if it has a set,
    else the top-ranked career if it has one, else None (the check is skipped)."""
    for career in (idea_career_id, top_career_id):
        if career and sets.get(career):
            return career
    return None
