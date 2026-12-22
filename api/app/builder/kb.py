"""The builder's typed view of a KB snapshot.

`KbView.of(snapshot)` accepts anything with `version` and `table(name) -> rows`, where each row
is a mapping with `id` plus the KB columns (app.kb.spec). That is the KbSnapshot of the KB read
service (BE4), or a test stand-in built from the CSVs. Only the columns the rules need are read.
Every collection is sorted by a content key, never by input order, so the result does not depend
on the order rows arrive in.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

Row = Mapping[str, Any]


class SnapshotLike(Protocol):
    @property
    def version(self) -> int: ...

    def table(self, name: str) -> Iterable[Row]: ...


def years_tenths(text: str | None) -> int | None:
    """Years until earning, in tenths of a year, from the sheet text ("5.5 years" -> 55).

    None = not known ("Varies by route", blank): the tie rule counts it as the longest route and
    it never raises a study-years conflict. Same reading as prototype/tools/build_data.py.
    """
    if not text:
        return None
    t = text.lower()
    if "varies" in t:
        return None
    t = re.sub(r"\bor more\b", "", t)
    if "plus" in t or "including" in t:
        t = re.split(r"\bplus\b|\bincluding\b|\+ exam|\bof training\b", t)[0]
    vals: list[int] = []
    for part in re.split(r"\bor\b", t):
        part = part.replace("years", "").replace("year", "")
        nums = [_tenths(x) for x in re.findall(r"\d+(?:\.\d+)?", part)]
        if not nums:
            continue
        vals.append(max(nums) if " to " in part else sum(nums))
    return min(vals) if vals else None


def _tenths(num: str) -> int:
    whole, _, frac = num.partition(".")
    return int(whole) * 10 + (int(frac[0]) if frac else 0)


@dataclass(frozen=True, slots=True)
class Career:
    id: str
    main_area: str
    second_area: str | None
    groups: tuple[str, ...]
    years: int | None  # tenths of a year
    exam_ids: tuple[str, ...]
    subjects_used: tuple[str, ...]
    tie_priority: int
    # Release 2 (stages 3-4): the degrees this career is open to, and "open to any degree".
    degree_ids: tuple[str, ...] = ()
    any_degree: bool = False


@dataclass(frozen=True, slots=True)
class Exam:
    id: str
    subjects_tested: str
    high_competition: bool | None


@dataclass(frozen=True, slots=True)
class Step:
    id: str
    career_id: str
    no: int
    type: str
    linked_ids: tuple[str, ...]
    exam_ids: tuple[str, ...]
    when_tag: str | None = None  # R2: sem_any, sem_mid, summer, final_sem (spec 6.8)


@dataclass(frozen=True, slots=True)
class Degree:
    id: str
    years: int  # whole years of study (3 when the sheet does not say)


@dataclass(frozen=True, slots=True)
class Internship:
    id: str
    career_ids: tuple[str, ...]
    degree_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Action:
    id: str
    career_id: str
    stages: tuple[str, ...]
    seq: int


@dataclass(frozen=True, slots=True)
class Talk:
    id: str
    topic: str


def _seq(action_id: str) -> int:
    m = re.search(r"_(\d+)$", action_id)
    return int(m.group(1)) if m else 0


def _flag(v: Any) -> bool:
    return v is True or str(v).strip().upper() in ("Y", "YES", "TRUE")


def degree_years(text: str | None) -> int:
    """Whole years of a degree from the sheet text ("4 years" -> 4); 3 when not readable."""
    m = re.search(r"\d+", text or "")
    return min(max(int(m.group()), 1), 6) if m else 3


def _hc(v: Any) -> bool | None:
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    return str(v).strip().upper() in ("Y", "YES", "TRUE")


@dataclass(frozen=True, slots=True)
class KbView:
    version: int
    careers: Mapping[str, Career]
    exams: Mapping[str, Exam]
    steps: Mapping[str, tuple[Step, ...]]  # career -> steps by step_no
    actions: Mapping[str, tuple[Action, ...]]  # career -> templates by seq
    deep_dive: Mapping[str, tuple[str, ...]]  # career -> question ids by q_no
    talk: tuple[Talk, ...]
    courses: frozenset[str]
    skills: frozenset[str]
    degrees: Mapping[str, Degree] = field(default_factory=dict)
    internships: tuple[Internship, ...] = ()

    @classmethod
    def of(cls, snap: SnapshotLike) -> KbView:
        careers: dict[str, Career] = {}
        for r in snap.table("careers"):
            careers[r["id"]] = Career(
                id=r["id"],
                main_area=r["main_area"],
                second_area=r.get("second_area"),
                groups=tuple(r.get("eligible_12th_groups") or ()),
                years=years_tenths(r.get("years_until_earning")),
                exam_ids=tuple(r.get("exam_ids") or ()),
                subjects_used=tuple(r.get("subjects_used") or ()),
                tie_priority=int(r["tie_priority"]),
                degree_ids=tuple(r.get("degree_ids") or ()),
                any_degree=_flag(r.get("open_to_any_degree")),
            )
        exams = {
            r["id"]: Exam(r["id"], r.get("subjects_tested") or "", _hc(r.get("high_competition")))
            for r in snap.table("entrance_exams")
        }
        steps: dict[str, list[Step]] = {}
        for r in snap.table("pathway_steps"):
            s = Step(
                id=r["id"],
                career_id=r["career_id"],
                no=int(r["step_no"] or 0),
                type=r["step_type"],
                linked_ids=tuple(r.get("course_or_skill_ids") or ()),
                exam_ids=tuple(r.get("exam_ids") or ()),
                when_tag=r.get("when_tag") or None,
            )
            steps.setdefault(s.career_id, []).append(s)
        actions: dict[str, list[Action]] = {}
        for r in snap.table("action_templates"):
            a = Action(
                r["id"], r["trigger_code"], tuple(r.get("applies_to_stages") or ()), _seq(r["id"])
            )
            actions.setdefault(a.career_id, []).append(a)
        dd: dict[str, list[tuple[int, str]]] = {}
        for r in snap.table("deep_dive_sets"):
            dd.setdefault(r["career_id"], []).append((int(r["q_no"] or 0), r["id"]))
        talk = sorted(
            (Talk(r["id"], r["topic"]) for r in snap.table("talk_it_over_questions")),
            key=lambda t: t.id,
        )
        return cls(
            version=snap.version,
            careers=careers,
            exams=exams,
            steps={k: tuple(sorted(v, key=lambda s: (s.no, s.id))) for k, v in steps.items()},
            actions={k: tuple(sorted(v, key=lambda a: (a.seq, a.id))) for k, v in actions.items()},
            deep_dive={k: tuple(i for _, i in sorted(v)) for k, v in dd.items()},
            talk=tuple(talk),
            courses=frozenset(r["id"] for r in snap.table("courses")),
            skills=frozenset(r["id"] for r in snap.table("skills")),
            degrees={
                r["id"]: Degree(r["id"], degree_years(r.get("duration_years")))
                for r in snap.table("degrees")
            },
            internships=tuple(
                sorted(
                    (
                        Internship(
                            r["id"],
                            tuple(r.get("career_ids") or ()),
                            tuple(r.get("degree_ids") or ()),
                        )
                        for r in snap.table("internship_types")
                    ),
                    key=lambda i: i.id,
                )
            ),
        )
