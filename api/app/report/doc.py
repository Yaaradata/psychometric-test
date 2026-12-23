"""Build the report input document (ai-call-design §7) from the builder's container.

Every ID in the container is resolved to approved KB text here, once. The AI job and the template
filler both read only this document, so they cannot name anything the container did not hold
(AC-44, AC-46). A container ID that is not in the snapshot is dropped, never invented.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Protocol

from app.report.parts import WORD_BUDGETS
from app.report.words import AREA_LABELS, CONCERN_TEXT

Row = Mapping[str, Any]


class SnapshotLike(Protocol):
    def table(self, name: str) -> Iterable[Row]: ...


def _index(snap: SnapshotLike, table: str, key: str = "id") -> dict[str, Row]:
    return {str(r[key]): r for r in snap.table(table) if r.get(key)}


_LINKED_SKILLS = re.compile(r"see the linked skills\.?", re.I)


def linked_ids(v: Any) -> list[str]:
    if isinstance(v, str):
        return [x.strip() for x in v.split("|") if x.strip()]
    return [str(x) for x in v or () if str(x).strip()]


def shown_step_text(row: Row, skills: Mapping[str, Row]) -> str:
    """The step's approved text. "See the linked skills." tells a student nothing on its own, so it
    is replaced by the names of those skills."""
    text = str(row["text"])
    if not _LINKED_SKILLS.fullmatch(text.strip()):
        return text
    names = [
        str(skills[i]["name"]) for i in linked_ids(row.get("course_or_skill_ids")) if i in skills
    ]
    return f"Practise these: {', '.join(names)}." if names else text


def build_report_doc(
    container: Mapping[str, Any],
    profile: Mapping[str, Any],
    snapshot: SnapshotLike,
    *,
    unknown_slots: Sequence[str] = (),
    student_questions: Sequence[str] = (),
    area_labels: Mapping[str, str] = AREA_LABELS,
) -> dict[str, Any]:
    """`profile` is the coded profile the builder read (spec 5.2); `unknown_slots` the stage slots
    the student left unknown; `student_questions` their masked questions (QF-12)."""
    careers = _index(snapshot, "careers")
    exams = _index(snapshot, "entrance_exams")
    courses = _index(snapshot, "courses")
    steps = _index(snapshot, "pathway_steps")
    skills = _index(snapshot, "skills")
    actions = _index(snapshot, "action_templates")
    talk = _index(snapshot, "talk_it_over_questions")
    worry_by_code = {str(r["worry_code"]): r for r in snapshot.table("worry_lines")}

    def step_list(ids: Iterable[str]) -> list[dict[str, str]]:
        return [{"id": i, "text": shown_step_text(steps[i], skills)} for i in ids if i in steps]

    def course_list(ids: Iterable[str]) -> list[dict[str, str]]:
        return [{"id": i, "name": str(courses[i]["name"])} for i in ids if i in courses]

    def skill_list(ids: Iterable[str]) -> list[dict[str, str]]:
        """The skills the shown steps link to: their names are in the step text."""
        linked = [
            x for i in ids if i in steps for x in linked_ids(steps[i].get("course_or_skill_ids"))
        ]
        return [
            {"id": i, "name": str(skills[i]["name"])} for i in dict.fromkeys(linked) if i in skills
        ]

    def named_in(rows: Sequence[Mapping[str, str]]) -> list[str]:
        """Courses an approved step text names. They join the container: the text is approved, so
        what it names is part of what the report may show (AC-44)."""
        text = " ".join(r["text"] for r in rows)
        return [
            i
            for i, c in courses.items()
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(str(c['name']))}(?![A-Za-z0-9])", text)
        ]

    def exams_named_in(rows: Sequence[Mapping[str, str]]) -> list[str]:
        """Exams an approved step text names (an alternative's step "Prepare for CUET (UG)"). They
        join the container like named courses, so the AI may repeat the approved step."""
        text = " ".join(r["text"] for r in rows)
        return [
            i
            for i, e in exams.items()
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(str(e['name']))}(?![A-Za-z0-9])", text)
        ]

    def exam_list(ids: Iterable[str]) -> list[dict[str, str]]:
        return [{"id": i, "name": str(exams[i]["name"])} for i in ids if i in exams]

    def career_title(cid: str) -> str:
        return str(careers[cid]["title"])

    edu = profile.get("education") or {}
    idea_p = profile.get("idea") or {}
    stage = str(container["stage"])

    main_id = str(container["main_career_id"])
    main_steps = step_list(container.get("steps", ()))
    main = {
        "career_id": main_id,
        "title": career_title(main_id),
        "steps": main_steps,
        "exams": exam_list(
            dict.fromkeys([*container.get("exams", ()), *exams_named_in(main_steps)])
        ),
        "courses": course_list(
            dict.fromkeys([*container.get("courses", ()), *named_in(main_steps)])
        ),
        "skills": skill_list(container.get("steps", ())),
    }

    alternatives: list[dict[str, Any]] = []
    for cid, sids in zip(
        container.get("alt_career_ids", ()), container.get("alt_steps", ()), strict=False
    ):
        linked = [x for i in sids if i in steps for x in steps[i].get("course_or_skill_ids") or ()]
        alt_steps = step_list(sids)
        alternatives.append(
            {
                "career_id": cid,
                "title": career_title(cid),
                "steps": alt_steps,
                "exams": exam_list(exams_named_in(alt_steps)),
                "courses": course_list(
                    dict.fromkeys([*(x for x in linked if x in courses), *named_in(alt_steps)])
                ),
                "skills": skill_list(sids),
            }
        )

    idea: dict[str, Any] | None = None
    if container.get("idea_career_id"):
        iid = str(container["idea_career_id"])
        idea = {
            "career_id": iid,
            "title": career_title(iid),
            "fit": container.get("idea_fit"),
            "concerns": [
                {"code": c, "text": CONCERN_TEXT[c]}
                for c in container.get("concerns", ())
                if c in CONCERN_TEXT
            ],
            "unmatched_text": None,
        }
    elif container.get("main_rule") == "idea_not_in_list" and idea_p.get("text"):
        idea = {
            "career_id": None,
            "title": None,
            "fit": "unmatched",
            "concerns": [],
            "unmatched_text": str(idea_p["text"]),
        }

    worry_rows = [worry_by_code[c] for c in container.get("worry_lines", ()) if c in worry_by_code]
    # Careers an approved step text names (a last step "Digital marketing executive" names that
    # career's title): they join the container like named courses, as `{"id": ...}` entries.
    shown = {main_id, *(a["career_id"] for a in alternatives), str(container.get("idea_career_id"))}
    step_text = " ".join(
        s["text"] for s in [*main_steps, *(x for a in alternatives for x in a["steps"])]
    )
    also_named = [
        {"id": i}
        for i, c in careers.items()
        if i not in shown
        and re.search(
            rf"(?<![A-Za-z0-9]){re.escape(str(c['title']))}(?![A-Za-z0-9])", step_text, re.I
        )
    ]
    worth = list(container.get("worth_exploring", ()))
    top = list(profile.get("top_areas") or ())[:3]
    notes = list(container.get("notes", ()))

    return {
        "job": "report",
        "stage": stage,
        "word_budgets": dict(WORD_BUDGETS),
        "profile_codes": {
            "group": edu.get("group"),
            "marks_band": edu.get("marks_band"),
            "idea_source": idea_p.get("source"),
            "idea_confidence": idea_p.get("confidence"),
            "worries": list(profile.get("worries") or ()),
            "worry_labels": [
                str(worry_by_code[c]["label"])
                for c in profile.get("worries") or ()
                if c in worry_by_code
            ],
            "unknown_slots": list(unknown_slots),
            # Subject names the student picked, so the model never guesses (YAA-203).
            "subjects_liked": [str(x) for x in (profile.get("subjects") or {}).get("liked") or ()],
            "subjects_hard": [str(x) for x in (profile.get("subjects") or {}).get("hard") or ()],
            # The student's own words after "Other" / "Got a seat" (masked at capture, banned
            # phrases already dropped by the controller), for part 1 "About you" (BE11).
            "other_words": {
                str(k): str(v) for k, v in (profile.get("other_words") or {}).items() if v
            },
        },
        "interests": {
            "top": [{"code": c, "label": area_labels.get(c, c)} for c in top],
            "worth_exploring": worth,
            "worth_labels": [area_labels.get(c, c) for c in worth],
            "interests_wide": bool(container.get("interests_wide")),
        },
        "idea": idea,
        "main": main,
        "alternatives": alternatives,
        "next_actions": [
            {"id": i, "text": str(actions[i]["text"])}
            for i in container.get("next_actions", ())
            if i in actions
        ],
        "worry_lines": [{"id": str(r["id"]), "text": str(r["text"])} for r in worry_rows],
        "talk_it_over": [
            {"id": i, "text": str(talk[i]["text"])}
            for i in container.get("talk_it_over", ())
            if i in talk
        ],
        "semester_plan": None,  # stage 3 only (FR-46, Release 2)
        "also_named": also_named,
        "notes": notes,
        "student_questions": list(student_questions),
    }
