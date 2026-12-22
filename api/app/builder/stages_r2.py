"""Release 2 rules of the pathway builder: stages 3-4 (tech spec 6.5, 6.6, 6.8, FR-46).

Pure like the rest of the builder: no clock, I/O, randomness or AI. Switched on by
`build(..., release="R2")` (APP_RELEASE=R2); the R1 stages never reach this module.

The semester plan has no dates: it is a list of semester numbers, each with the step and
internship IDs placed in it (spec 6.8). Placement rules, by the step's `when_tag`:
- `sem_any` (and no tag): the first semester still to come (skills and projects start early).
- `sem_mid`: the middle of the semesters still to come.
- `summer`: the first semester that is followed by a summer break (an even semester that is not
  the last one). If none is left, the first semester to come.
- `final_sem`: the last 2 semesters (portfolio and placement prep): steps in step order, the first
  half in the second-to-last semester, the rest in the last one. Never before the first semester.
Internships (internship_types linked to the main career or the degree) go in summers, one per
summer; any left over share the first summer. Steps after the degree (first job, growth) are not
in the plan.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.builder.kb import KbView, Step

R2_STAGES = ("college_1_3", "final_year")
# Order of the 10 interest areas, used to break equal scores (tech spec 6.3).
AREA_ORDER = ("BLD", "COD", "SCI", "HLT", "PPL", "CRT", "BIZ", "NUM", "GOV", "NAT")
# Steps before college: a stage 3 student is already past them.
_BEFORE_COLLEGE = {"12th", "entrance", "admission", "course"}
# Steps after the degree are in the pathway but not in the semester plan.
_AFTER_DEGREE = {"first_job", "growth"}
MIN_CAREERS = 3
MAX_INTERNSHIPS = 2


def interest_ranking(scores: Mapping[str, int]) -> list[str]:
    return sorted(AREA_ORDER, key=lambda a: (-scores.get(a, 0), AREA_ORDER.index(a)))


def top_areas(scores: Mapping[str, int], n: int = 2) -> list[str]:
    return interest_ranking(scores)[:n]


def career_pool(
    kb: KbView, degree: str | None, scores: Mapping[str, int]
) -> tuple[frozenset[str], bool]:
    """The careers open to a degree, and whether the degree is missing from the KB.

    Linked careers come first. A degree with no KB pathway (or "other") gets the rare-degree
    fallback: careers open to any degree whose main area is one of the student's top 2 areas.
    Fewer than 3 careers are topped up with the careers open to any degree.
    """
    linked = {c.id for c in kb.careers.values() if degree and degree in c.degree_ids}
    anyd = [c for c in kb.careers.values() if c.any_degree]
    if not linked:
        top = set(top_areas(scores))
        pool = {c.id for c in anyd if c.main_area in top}
        if len(pool) < MIN_CAREERS:
            pool |= {c.id for c in anyd}
        return frozenset(pool), True
    if len(linked) < MIN_CAREERS:
        linked |= {c.id for c in anyd}
    return frozenset(linked), False


def stage_steps(steps: Sequence[Step], stage: str) -> list[Step]:
    """Pathway steps from the student's starting point (spec 6.6).

    Stage 3: from "during college" (everything after the 12th, entrance, admission and course
    steps). Stage 4: from "final year" (the first `final_year` step; the first job when the
    career has none).
    """
    body = [s for s in steps if not s.type.startswith("next_3_months")]
    if stage == "college_1_3":
        return [s for s in body if s.type not in _BEFORE_COLLEGE]
    start = next((i for i, s in enumerate(body) if s.type == "final_year"), None)
    if start is None:
        start = next((i for i, s in enumerate(body) if s.type == "first_job"), len(body))
    return body[start:]


def semesters_total(degree_years: int) -> int:
    return 2 * degree_years


def semester_plan(
    all_steps: Sequence[Step],
    internship_ids: Sequence[str],
    year: int,
    total: int,
) -> list[dict[str, Any]]:
    """The rule-based plan from the student's current semester (year y -> 2y-1) to the last."""
    steps = [s for s in all_steps if s.type not in _AFTER_DEGREE]
    first = min(max(2 * year - 1, 1), total)
    sems = list(range(first, total + 1))
    summers = [s for s in sems if s % 2 == 0 and s < total]
    placed: dict[int, list[dict[str, str]]] = {s: [] for s in sems}

    def put(sem: int, kind: str, ident: str) -> None:
        placed[sem].append({"kind": kind, "id": ident})

    summer = summers[0] if summers else first
    final = [s for s in steps if s.when_tag == "final_sem"]
    half = len(final) // 2
    final_pos = {s.id: (total - 1 if i < half else total) for i, s in enumerate(final)}
    for s in steps:
        tag = s.when_tag
        if tag == "sem_mid":
            sem = first + (len(sems) - 1) // 2
        elif tag == "summer":
            sem = summer
        elif tag == "final_sem":
            sem = max(final_pos[s.id], first)
        else:
            sem = first
        put(sem, "step", s.id)
    for i, iid in enumerate(internship_ids):
        put(summers[i] if i < len(summers) else summer, "internship", iid)
    return [{"semester": s, "items": placed[s]} for s in sems]
