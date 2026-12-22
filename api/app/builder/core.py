"""`build(profile, kb_snapshot, rules_config) -> BuildResult`: the deterministic pathway builder.

A pure function (ADR-0004): no clock, randomness, I/O, environment or AI. It reads only coded
profile fields (never `idea.text` or other free text). Rank scores are whole numbers of half
points (2 x S[main] + S[second] ...), so there is no floating point. Ties are broken by the
4-step rule of 19 Dec 2026 and never by the career ID; tie_priority is unique, so every order is
total and the result does not depend on the order of the KB rows.

Ported from the prototype ENGINE (`eligible`, `ideaFit`, `rankCareers`, `tieDetail`, `pickMain`,
`pickAlts`, `run`); the persona golden files in tests/golden pin the two together.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cmp_to_key
from typing import Any

from app.builder.kb import Career, KbView, SnapshotLike, Step
from app.builder.rules import DEFAULT_RULES, RulesConfig
from app.builder.stages_r2 import (
    MAX_INTERNSHIPS,
    R2_STAGES,
    career_pool,
    interest_ranking,
    semester_plan,
    semesters_total,
    stage_steps,
    top_areas,
)

R1_STAGES = ("studying_12th", "finished_12th")
# Step types that are not part of the pathway itself (they feed next actions).
_NEXT_TYPES = {
    "studying_12th": "next_3_months_stage1",
    "finished_12th": "next_3_months_stage2",
    "college_1_3": "next_3_months_stage3",
    "final_year": "next_3_months_stage4",
}
_SOURCE_TALK = {
    "family": "source_family",
    "media": "source_media",
    "salary": "source_salary",
    "friends": "source_friends",
    "teacher": "source_teacher",
}
_WORRY_TALK = {
    "money_fees": "worry_money_fees",
    "near_home": "worry_near_home",
    "competition": "worry_competition",
    "marks": "worry_marks",
}


class BuildError(ValueError):
    """The profile cannot be built (for example a Release 2 stage in the R1 builder)."""


def canonical(value: Any) -> bytes:
    """Canonical JSON: sorted keys, no whitespace, UTF-8 (ADR-0004)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class BuildResult:
    container: Mapping[str, Any]
    input_hash: str
    output_hash: str
    kb_version: int
    rules_version: str


# ------------------------------------------------------------------------------------------
# Profile: the coded fields the rules use (spec 5.2). Nothing else is read.
# ------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _P:
    stage: str
    group: str | None
    marks_band: str | None
    liked: tuple[str, ...]
    hard: tuple[str, ...]
    has_idea: bool
    idea_ids: tuple[str, ...]
    source: str | None
    confidence: int | None
    worries: tuple[str, ...]
    study_years: str | None
    earn_soon: str | None
    scores: Mapping[str, int]
    strengths: Mapping[str, str]
    wide: bool
    worth: tuple[str, ...]
    rc_career: str | None
    rc_answers: Mapping[str, str]
    # Release 2 (stages 3-4). `pool` = the career IDs open to the degree; None = use the group.
    degree: str | None = None
    year: int | None = None
    plan: str | None = None
    planned_exams: tuple[str, ...] = ()
    pool: frozenset[str] | None = None

    def codes(self) -> dict[str, Any]:
        out = self._r1_codes()
        if self.stage in R2_STAGES:
            out.update(
                degree=self.degree,
                year=self.year,
                plan=self.plan,
                planned_exams=sorted(self.planned_exams),
            )
        return out

    def _r1_codes(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "group": self.group,
            "marks_band": self.marks_band,
            "liked": sorted(self.liked),
            "hard": sorted(self.hard),
            "has_idea": self.has_idea,
            "idea_ids": list(self.idea_ids),
            "source": self.source,
            "confidence": self.confidence,
            "worries": list(self.worries),
            "study_years": self.study_years,
            "earn_soon": self.earn_soon,
            "scores": dict(self.scores),
            "strengths": dict(self.strengths),
            "wide": self.wide,
            "worth": list(self.worth),
            "rc_career": self.rc_career,
            "rc_answers": dict(self.rc_answers),
        }


def _known(v: Any) -> Any:
    return None if v in (None, "", "unknown") else v


def _year(v: Any) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _profile(p: Mapping[str, Any]) -> _P:
    edu = p.get("education") or {}
    subj = p.get("subjects") or {}
    idea = p.get("idea") or None
    cons = p.get("constraints") or {}
    rc = p.get("reality_check") or {}
    scores = {str(k): int(v) for k, v in (p.get("interest_scores") or {}).items()}
    conf = _known(idea.get("confidence")) if idea else None
    return _P(
        stage=str(p.get("stage")),
        group=_known(edu.get("group")),
        marks_band=_known(edu.get("marks_band")) or _known(edu.get("score_band")),
        liked=tuple(subj.get("liked") or ()),
        hard=tuple(subj.get("hard") or ()),
        has_idea=idea is not None,
        idea_ids=tuple(idea.get("matched_career_ids") or ()) if idea else (),
        source=_known(idea.get("source")) if idea else None,
        confidence=int(conf) if conf is not None else None,
        worries=tuple(w for w in (p.get("worries") or ()) if _known(w)),
        study_years=_known(cons.get("study_years")),
        earn_soon=_known(cons.get("earn_soon")),
        scores=scores,
        strengths={str(k): str(v) for k, v in (p.get("strengths") or {}).items()},
        wide=bool(p.get("interests_wide")),
        worth=tuple(p.get("worth_exploring") or ()),
        rc_career=_known(rc.get("career_id")),
        rc_answers={str(k): str(v) for k, v in (rc.get("answers") or {}).items()},
        degree=_known(edu.get("degree")),
        year=_year(edu.get("year")),
        plan=_known(p.get("plan_after_degree")),
        planned_exams=tuple(str(e) for e in ((p.get("exams") or {}).get("planned") or ())),
    )


# ------------------------------------------------------------------------------------------
# Rules
# ------------------------------------------------------------------------------------------


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s.lower())).strip()


def _has(n: str, phrase: str) -> bool:
    return f" {phrase} " in f" {n} "


def _subject(s: str) -> str:
    """Subject name for matching: "Maths" and "Math" match "Mathematics"."""
    n = _norm(s)
    return "mathematics" if n in ("math", "maths") else n


def eligible(c: Career, group: str | None) -> bool:
    return "all" in c.groups or (group is not None and group in c.groups)


def _open(c: Career, p: _P) -> bool:
    """Open to this student: by degree (stages 3-4) or by 12th group (stages 1-2)."""
    return c.id in p.pool if p.pool is not None else eligible(c, p.group)


def conflicts(c: Career, p: _P, rules: RulesConfig) -> tuple[str, ...]:
    out: list[str] = []
    limit = rules.study_limit(p.study_years)
    if c.years is not None and limit is not None and c.years > limit:
        out.append("long_study")
    if p.earn_soon == "quickly" and c.years is not None and c.years >= rules.earn_soon_long_route:
        out.append("earn_soon_conflict")
    return tuple(out)


@dataclass(frozen=True, slots=True)
class IdeaFit:
    career_id: str
    fit: str
    score: int
    concerns: tuple[str, ...]
    eligible: bool
    high_competition: bool


def idea_fit(cid: str, p: _P, kb: KbView, rules: RulesConfig) -> IdeaFit:
    c = kb.careers[cid]
    a = p.scores.get(c.main_area, 0)
    ok = _open(c, p)
    concerns = list(conflicts(c, p, rules))
    tested = [kb.exams[e].subjects_tested.lower() for e in c.exam_ids if e in kb.exams]
    hard_hit = any(
        _subject_key(h) in s for h in p.hard for s in tested
    )  # substring, as the prototype
    if hard_hit:
        concerns.append("hard_subject_in_exam")
    if p.rc_career == cid:
        qs = set(kb.deep_dive.get(cid, ()))
        nos = sum(1 for q, ans in p.rc_answers.items() if q in qs and ans == "no")
        if nos >= rules.reality_check_no_min:
            concerns.append("reality_check_no")
    hc = p.marks_band == "below_60" and any(
        e in kb.exams
        and (
            kb.exams[e].high_competition is True
            or (kb.exams[e].high_competition is None and e in rules.high_competition_fallback)
        )
        for e in c.exam_ids
    )
    if not ok:
        fit = "low"
    elif a >= rules.strong_min and not concerns:
        fit = "strong"
    elif a < rules.low_below or len(concerns) >= rules.low_concerns:
        fit = "low"
    else:
        fit = "partial"
    return IdeaFit(cid, fit, a, tuple(concerns), ok, hc)


def _subject_key(h: str) -> str:
    k = h.lower()
    return "mathematics" if k in ("maths", "math") else k


@dataclass(frozen=True, slots=True)
class Ranked:
    career: Career
    half_points: int  # rank score x 2
    conflicts: tuple[str, ...]
    adj: int


def _tie_facts(c: Career, p: _P, kb: KbView) -> tuple[int, int]:
    su = [_subject(x) for x in c.subjects_used]
    ex = _norm(" ".join(kb.exams[e].subjects_tested if e in kb.exams else "" for e in c.exam_ids))
    liked = sum(1 for x in p.liked if _subject(x) in su)

    def is_hard(x: str) -> bool:
        k = _subject(x)
        if k in su or _has(ex, k):
            return True
        return k == "mathematics" and (_has(ex, "maths") or _has(ex, "math"))

    return liked, sum(1 for x in p.hard if is_hard(x))


@dataclass(frozen=True, slots=True)
class TieDecision:
    v: int  # < 0: a first
    step: int  # 0 = no difference
    sub: str | None = None


def tie_detail(a: Ranked, b: Ranked, p: _P, kb: KbView, main: Career | None) -> TieDecision:
    """The 4-step tie rule (ADR-0004, 19 Dec 2026). Never the career ID."""
    # 1. Alternatives only: not needing the main pathway's entrance exam comes first.
    if main is not None:
        sa = any(e in main.exam_ids for e in a.career.exam_ids)
        sb = any(e in main.exam_ids for e in b.career.exam_ids)
        if sa != sb:
            return TieDecision(1 if sa else -1, 1)
    # 2. Fewer conflicts; with earn soon "quickly", then the shorter route (blank = longest).
    if len(a.conflicts) != len(b.conflicts):
        return TieDecision(-1 if len(a.conflicts) < len(b.conflicts) else 1, 2, "conflicts")
    if p.earn_soon == "quickly":
        ya, yb = a.career.years, b.career.years
        if ya != yb:
            a_first = yb is None or (ya is not None and ya < yb)
            return TieDecision(-1 if a_first else 1, 2, "duration")
    # 3. More liked subjects used, then fewer hard subjects tested.
    la, ha = _tie_facts(a.career, p, kb)
    lb, hb = _tie_facts(b.career, p, kb)
    if la != lb:
        return TieDecision(-1 if la > lb else 1, 3, "liked")
    if ha != hb:
        return TieDecision(-1 if ha < hb else 1, 3, "hard")
    # 4. Lower tie_priority (unique, so this always decides).
    if a.career.tie_priority != b.career.tie_priority:
        return TieDecision(-1 if a.career.tie_priority < b.career.tie_priority else 1, 4)
    return TieDecision(0, 0)


def _order(items: list[Ranked], p: _P, kb: KbView, main: Career | None) -> list[Ranked]:
    def cmp(a: Ranked, b: Ranked) -> int:
        if a.half_points != b.half_points:
            return -1 if a.half_points > b.half_points else 1
        return tie_detail(a, b, p, kb, main).v

    return sorted(items, key=cmp_to_key(cmp))


def rank_careers(p: _P, kb: KbView, rules: RulesConfig) -> list[Ranked]:
    out: list[Ranked] = []
    for c in kb.careers.values():
        if not _open(c, p):
            continue
        cf = conflicts(c, p, rules)
        st = p.strengths.get(c.main_area)
        adj = (
            rules.strong_adjustment
            if st == "strong"
            else rules.not_yet_adjustment
            if st == "not_yet"
            else 0
        )
        second = p.scores.get(c.second_area, 0) if c.second_area else 0
        hp = 2 * p.scores.get(c.main_area, 0) + second - 2 * rules.conflict_penalty * len(cf)
        out.append(Ranked(c, hp + 2 * adj, cf, adj))
    return _order(out, p, kb, None)


def _tie_notes(
    items: Sequence[Ranked], p: _P, kb: KbView, main: Career | None, upto: int
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i in range(min(len(items), upto) - 1):
        a, b = items[i], items[i + 1]
        if a.half_points != b.half_points:
            continue
        d = tie_detail(a, b, p, kb, main)
        if d.step:
            note: dict[str, Any] = {"step": d.step, "first": a.career.id, "second": b.career.id}
            if d.sub:
                note["sub"] = d.sub
            out.append(note)
    return out


def _pick_alts(
    main: Career, rank: list[Ranked], wide: bool, p: _P, kb: KbView
) -> tuple[Ranked, Ranked, list[Ranked]]:
    rest = _order([x for x in rank if x.career.id != main.id], p, kb, main)
    mm = main.main_area
    if wide:
        a1 = next((x for x in rest if x.career.main_area != mm), rest[0])
        a2 = next(
            (
                x
                for x in rest
                if x.career.main_area not in (mm, a1.career.main_area) and x is not a1
            ),
            None,
        ) or next(x for x in rest if x is not a1)
    else:
        a1 = rest[0]
        if a1.career.main_area != mm:
            a2 = rest[1]
        else:
            a2 = next((x for x in rest if x.career.main_area != mm), rest[1])
    return a1, a2, rest


def _steps(kb: KbView, cid: str, stage: str) -> list[Step]:
    """The pathway from the student's starting point (finished 12th skips the 12th step)."""
    if stage in R2_STAGES:
        return stage_steps(kb.steps.get(cid, ()), stage)
    return [
        s
        for s in kb.steps.get(cid, ())
        if not s.type.startswith("next_3_months")
        and not (stage == "finished_12th" and s.type == "12th")
    ]


def _short_steps(kb: KbView, cid: str, stage: str, n: int) -> list[str]:
    all_ = _steps(kb, cid, stage)

    def first(*types: str) -> Step | None:
        return next((s for s in all_ if s.type in types), None)

    picks = [
        first("entrance", "admission"),
        first("course"),
        first("selection_exam") or first("during_study"),
        first("first_job"),
    ]
    chosen = {s.id for s in picks if s is not None}
    return [s.id for s in all_ if s.id in chosen][:n]


def _next_actions(kb: KbView, cid: str, stage: str, n: int) -> list[str]:
    acts = [a.id for a in kb.actions.get(cid, ()) if stage in a.stages]
    if acts:
        return acts[:n]
    return [s.id for s in kb.steps.get(cid, ()) if s.type == _NEXT_TYPES[stage]][:n]


def _talk(p: _P, fit: str | None, kb: KbView, n: int) -> list[str]:
    trigs: list[str] = []
    src = _SOURCE_TALK.get(p.source or "")
    if p.has_idea and src:
        trigs.append(src)
    if fit:
        trigs.append("fit_" + fit)
    for w in p.worries:
        if w in _WORRY_TALK:
            trigs.append(_WORRY_TALK[w])
            break
    if p.earn_soon == "quickly":
        trigs.append("earn_quickly")
    if not p.has_idea:
        trigs.append("no_idea")
    trigs += ["always", "no_idea", "fit_strong"]
    out: list[str] = []
    for t in trigs:
        q = next((x for x in kb.talk if x.topic == t), None)
        if q and q.id not in out:
            out.append(q.id)
        if len(out) == n:
            break
    return out


def _uniq(xs: list[str]) -> list[str]:
    return list(dict.fromkeys(xs))


# ------------------------------------------------------------------------------------------
# build
# ------------------------------------------------------------------------------------------


def build(
    profile: Mapping[str, Any],
    kb_snapshot: SnapshotLike | KbView,
    rules_config: RulesConfig = DEFAULT_RULES,
    release: str = "R1",
) -> BuildResult:
    """`release` is the APP_RELEASE setting. R1 builds stages 1-2 only; R2 adds stages 3-4."""
    rules = rules_config
    kb = kb_snapshot if isinstance(kb_snapshot, KbView) else KbView.of(kb_snapshot)
    p = _profile(profile)
    r2 = release == "R2" and p.stage in R2_STAGES
    if p.stage not in R1_STAGES and not r2:
        raise BuildError(
            f"stage {p.stage!r} is not built in Release 1 (only {', '.join(R1_STAGES)})"
        )
    missing_degree = False
    if r2:
        pool, missing_degree = career_pool(kb, p.degree, p.scores)
        p = replace(p, pool=pool)
    rank = rank_careers(p, kb, rules)
    if len(rank) < 3:
        raise BuildError(
            "fewer than 3 careers are open to this degree"
            if r2
            else "fewer than 3 careers are open to this 12th group"
        )

    # main career (6.5)
    idea: IdeaFit | None = None
    ids = [i for i in p.idea_ids if i in kb.careers]
    if ids:
        idea = idea_fit(ids[0], p, kb, rules)
        if idea.fit != "low":
            main_id, rule = idea.career_id, "idea_fit_ok"
        elif p.confidence == rules.confident:
            main_id, rule = idea.career_id, "idea_low_but_very_sure"
        else:
            main_id, rule = rank[0].career.id, "idea_low_top_ranked"
    else:
        main_id = rank[0].career.id
        rule = "idea_not_in_list" if p.has_idea else "no_idea"
    main = kb.careers[main_id]

    a1, a2, rest = _pick_alts(main, rank, p.wide, p, kb)
    alts = [a1, a2]
    upto = max(rest.index(a1), rest.index(a2)) + 2
    main_steps = _steps(kb, main_id, p.stage)
    linked = [i for s in main_steps for i in s.linked_ids]

    notes: list[str] = []
    if p.marks_band is None and p.stage != "final_year":  # stage 4 is not asked for marks
        notes.append("marks_unknown")
    if p.study_years is None and not r2:  # asked in stages 1-2 only
        notes.append("study_years_unknown")
    if p.earn_soon is None and p.stage != "college_1_3":  # not asked in stage 3
        notes.append("earn_soon_unknown")
    if (
        not p.has_idea
        and p.rc_career == main_id
        and any(v == "no" for k, v in p.rc_answers.items() if k in kb.deep_dive.get(main_id, ()))
    ):
        notes.append("reality_check_no")

    container: dict[str, Any] = {
        "stage": p.stage,
        "main_career_id": main_id,
        "main_rule": rule,
        "main_conflicts": list(conflicts(main, p, rules)),
        "alt_career_ids": [x.career.id for x in alts],
        "alt_conflicts": [list(x.conflicts) for x in alts],
        "idea_career_id": idea.career_id if idea else None,
        "idea_fit": idea.fit if idea else None,
        "concerns": list(idea.concerns) if idea else [],
        "high_competition": idea.high_competition if idea else False,
        "rank": [
            {
                "career_id": x.career.id,
                "rank_score_half_points": x.half_points,
                "conflicts": list(x.conflicts),
                "strength_adj": x.adj,
            }
            for x in rank[: rules.rank_shown]
        ],
        "tie_notes": {
            "main": _tie_notes(rank, p, kb, None, 2) if main_id == rank[0].career.id else [],
            "alternatives": _tie_notes(rest, p, kb, main, upto),
        },
        "steps": [s.id for s in main_steps],
        "alt_steps": [_short_steps(kb, x.career.id, p.stage, rules.alt_short_steps) for x in alts],
        "courses": _uniq([i for i in linked if i in kb.courses]),
        "skills": _uniq([i for i in linked if i in kb.skills]),
        "exams": _uniq([e for s in main_steps for e in s.exam_ids]),
        "internships": [],
        "next_actions": _next_actions(kb, main_id, p.stage, rules.next_actions),
        "worry_lines": list(p.worries[: rules.worry_lines]),
        "talk_it_over": _talk(p, idea.fit if idea else None, kb, rules.talk_it_over),
        "worth_exploring": list(p.worth),
        "interests_wide": p.wide,
        "notes": notes,
    }
    if r2:
        container.update(_r2_parts(p, kb, main_id, main_steps, missing_degree))
    input_hash = sha256_hex(
        canonical(p.codes()) + str(kb.version).encode() + rules.version.encode()
    )
    return BuildResult(
        container=container,
        input_hash=input_hash,
        output_hash=sha256_hex(canonical(container)),
        kb_version=kb.version,
        rules_version=rules.version,
    )


def _r2_parts(
    p: _P, kb: KbView, main_id: str, main_steps: list[Step], missing_degree: bool
) -> dict[str, Any]:
    """The extra container fields of stages 3-4 (spec 5.3, 6.5, 6.6, 6.8)."""
    out: dict[str, Any] = {
        "interest_ranking": interest_ranking(p.scores),
        "top_areas": top_areas(p.scores),
        # The report endpoint writes one missing_degree_log row (masked text, no session ID).
        "missing_degree_log": {"stage": p.stage} if missing_degree else None,
    }
    if p.stage == "final_year" and p.plan == "masters":
        # Masters: the exams are the student's S4-5 picks that are in the KB, not the career's.
        out["exams"] = sorted({e for e in p.planned_exams if e in kb.exams})
    if p.stage == "college_1_3":
        interns = [
            i.id
            for i in kb.internships
            if main_id in i.career_ids or (p.degree is not None and p.degree in i.degree_ids)
        ][:MAX_INTERNSHIPS]
        degree = kb.degrees.get(p.degree or "")
        out["internships"] = interns
        out["semester_plan"] = semester_plan(
            main_steps,
            interns,
            p.year or 1,
            semesters_total(degree.years if degree else 3),
        )
    return out
