"""How each `content/wave1` sheet maps onto a KB table (db/migrations/0003, 0007).

A `Sheet` names the CSV file, the table, the id column, which cells hold references to other
sheets (so the loader can check them), and `to_row`, which turns one CSV row into the table's
content columns. The governance columns (status, version, release, source_*, author) are added by
the loader, never taken from the CSV (ADR-0008).

Sheets with no KB table yet are listed in `NOT_LOADED` with the reason; they are still read and
size/encoding-checked, but nothing is written for them.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

AREAS = ("BLD", "COD", "SCI", "HLT", "PPL", "CRT", "BIZ", "NUM", "GOV", "NAT")
STAGES = ("studying_12th", "finished_12th", "college_1_3", "final_year")
GROUPS = ("maths_bio", "maths_cs", "pure_sci_bio", "commerce", "arts", "vocational", "other")

WORRY_CODES = (
    "marks",
    "money_fees",
    "family_expectations",
    "dont_know_options",
    "competition",
    "near_home",
    "other",
)
EXAM_KINDS = ("exam", "marks_based")
DISTRESS_LANGUAGES = ("en", "ta", "tanglish")
# pathway_steps.csv step_type -> the action_templates.csv stage whose lines it copies.
NEXT_3_MONTHS_STAGE = {
    "next_3_months_stage1": "studying_12th",
    "next_3_months_stage2": "finished_12th",
}

Row = dict[str, str]
Content = dict[str, Any]


def split(cell: str) -> list[str]:
    """A `|`-separated cell as a list. Empty cell -> []."""
    return [p.strip() for p in cell.split("|") if p.strip()]


def groups(cell: str) -> list[str]:
    """CSV tokens are upper-case (MATHS_BIO, ALL); the DB stores lower-case, `all` alone.

    DEGREE_REQUIRED (a course that needs a degree first, e.g. MBA) is not a 12th group: it is
    dropped here and sets `needs_degree_first` instead (see `needs_degree_first`).
    """
    out = [g.lower() for g in split(cell) if g.upper() != "DEGREE_REQUIRED"]
    return ["all"] if "all" in out else out


def needs_degree_first(cell: str) -> bool:
    """True when the cell holds DEGREE_REQUIRED (ADR-0013: the course sets needs_degree_first)."""
    return any(g.upper() == "DEGREE_REQUIRED" for g in split(cell))


def source_url_of(r: Row) -> str | None:
    """The row's source URL, or None when the sheet says there is none ("n/a (team-drafted)")."""
    url = r.get("source_url", "").strip()
    return None if not url or url.lower().startswith("n/a") else url


def _opt(cell: str) -> str | None:
    cell = cell.strip()
    return cell or None


@dataclass(frozen=True)
class Ref:
    """A cell that must hold IDs found in another sheet (`kind` names the ID pool)."""

    column: str
    kinds: tuple[str, ...]


@dataclass(frozen=True)
class Sheet:
    file: str
    table: str
    id_col: str
    kind: str  # ID pool this sheet's ids belong to
    to_row: Callable[[Row], Content]
    # Columns the table cannot hold today: reported as "not stored", never silently dropped.
    dropped: tuple[str, ...] = ()
    refs: tuple[Ref, ...] = ()
    array_cols: tuple[str, ...] = ()
    # Free-text columns scanned for dates, fees, salaries, colleges and instruction-like text.
    text_cols: tuple[str, ...] = ()
    required: tuple[str, ...] = ()
    derive_id: Callable[[Row], str] | None = None
    # Rows that are copies of another sheet's rows and so are not loaded from this one.
    skip: Callable[[Row], bool] | None = None


def _career(r: Row) -> Content:
    tp = r.get("tie_priority", "").strip()
    return {
        "title": r["title"].strip(),
        "main_area": r["main_area"].strip(),
        "second_area": _opt(r["second_area"]),
        "eligible_12th_groups": groups(r["eligible_12th_groups"]),
        "what_the_work_is": r["what_the_work_is"].strip(),
        "a_day_in_the_job": _opt(r["a_day_in_the_job"]),
        "typical_start": _opt(r["typical_start"]),
        "years_until_earning": _opt(r["years_until_earning"]),
        "nco_code": _opt(r["nco_code"]),
        "course_ids": split(r["course_ids"]),
        "exam_ids": split(r["exam_ids"]),
        "skill_ids": split(r["skill_ids"]),
        "subjects_used": split(r["subjects_used"]),
        "tie_priority": int(tp) if tp.isdigit() else None,
    }


def alias_ranks(r: Row) -> list[int] | None:
    """The `ranks` cell as ints; None when blank (the sheet order is kept). A non-number is -1."""
    cell = r.get("ranks", "").strip()
    if not cell:
        return None
    return [int(p) if p.isascii() and p.isdigit() else -1 for p in split(cell)]


def _alias(r: Row) -> Content:
    """maps_to_career_ids sorted by rank: the array order IS the rank (ADR-0013).

    The ranks are checked first (checks.py), so here they are exactly 1..n.
    """
    ids = split(r["maps_to_career_ids"])
    ranks = alias_ranks(r)
    if ranks is not None and len(ranks) == len(ids):
        ids = [i for _, i in sorted(zip(ranks, ids, strict=True))]
    return {
        "alias_text": r["alias_text"].strip(),
        "maps_to_career_ids": ids,
        "note": _opt(r["note"]),
    }


def _course(r: Row) -> Content:
    return {
        "name": r["name"].strip(),
        "level": r["level"].strip(),
        "duration_years": _opt(r["duration_years"]),
        "eligible_12th_groups": groups(r["eligible_12th_groups"]),
        "needs_degree_first": needs_degree_first(r["eligible_12th_groups"]),
        "entrance_exam_ids": split(r["entrance_exam_ids"]),
        "regulator_or_body": _opt(r["regulator_or_body"]),
    }


def _exam(r: Row) -> Content:
    out: Content = {
        "name": r["name"].strip(),
        "conducting_body": _opt(r["conducting_body"]),
        "used_for": _opt(r["used_for"]),
        "subjects_tested": _opt(r["subjects_tested"]),
        "eligibility_basics": _opt(r["eligibility_basics"]),
        "kind": r["kind"].strip(),
        "high_competition": {"Y": True, "N": False}.get(r["high_competition"].strip()),
        "student_answer": _opt(r["student_answer"]),
    }
    if r["dates_note"].strip():  # else the column default applies
        out["dates_note"] = r["dates_note"].strip()
    return out


def _step(r: Row) -> Content:
    return {
        "career_id": r["career_id"].strip(),
        "step_no": int(r["step_no"]) if r["step_no"].strip().isdigit() else None,
        "step_type": r["step_type"].strip(),
        "title": r["title"].strip(),
        "text": r["text"].strip(),
        "course_or_skill_ids": split(r["course_or_skill_ids"]),
        "exam_ids": split(r["exam_ids"]),
    }


def _skill(r: Row) -> Content:
    return {
        "name": r["name"].strip(),
        "interest_area": _opt(r["interest_area"]),
        "where_to_learn": _opt(r["where_to_learn"]),
    }


def _deep_dive(r: Row) -> Content:
    return {
        "career_id": r["career_id"].strip(),
        "q_no": int(r["q_no"]) if r["q_no"].strip().isdigit() else None,
        "question": r["question"].strip(),
        "options": split(r["options"]),
        "concern_tag": _opt(r["concern_tag"]),
    }


def _action(r: Row) -> Content:
    # The table has no career column: the career id goes in trigger_code, the stage in
    # applies_to_stages. The sequence number stays in the id (ACT_..._1).
    return {
        "applies_to_stages": split(r["stage"]),
        "trigger_code": r["career_id"].strip(),
        "text": r["text"].strip(),
    }


def _talk(r: Row) -> Content:
    return {"topic": r["trigger"].strip(), "text": r["text"].strip()}


def _banned(r: Row) -> Content:
    return {"phrase": r["phrase"].strip(), "reason": _opt(r["reason"])}


def _distress(r: Row) -> Content:
    # `language` is a required sheet column (ADR-0013, YAA-109): no default, checked in checks.py.
    return {
        "term": r["term"].strip(),
        "level": r["level"].strip(),
        "language": r["language"].strip(),
    }


def _worry(r: Row) -> Content:
    # The sheet's `line` column is the table's `text`. concern_code stays NULL (ADR-0013).
    return {
        "worry_code": r["worry_code"].strip(),
        "label": r["label"].strip(),
        "text": r["line"].strip(),
        "action": r["action"].strip(),
    }


def _group_subjects(r: Row) -> Content:
    return {"group_code": r["group_code"].strip().lower(), "subjects": split(r["subjects"])}


def _glossary(r: Row) -> Content:
    return {"term": r["term"].strip(), "student_answer": r["student_answer"].strip()}


DISTRESS_SCREEN_LEVELS = ("stress", "self_harm", "any")
DISTRESS_SCREEN_PARTS = ("pause_text", "helpline_block", "welcome_back", "buttons")


def _distress_screen(r: Row) -> Content:
    return {"level": r["level"].strip(), "part": r["part"].strip(), "text": r["text"].strip()}


def _slug(prefix: str, text: str) -> str:
    """Stable id from the exact words: a readable slug plus 6 hex of the text's hash, so
    'sure shot' and 'sure-shot' stay different rows.

    Only ASCII letters and digits go into the readable part: an id must match the loader's id
    rule, and Tamil-script letters do not (YAA-184). A Tamil term gets the prefix and the hash.
    """
    out = "".join(c if c.isascii() and c.isalnum() else "_" for c in text.upper()).strip("_")
    while "__" in out:
        out = out.replace("__", "_")
    tag = hashlib.sha256(text.strip().lower().encode()).hexdigest()[:6]
    return f"{prefix}{out[:60]}_{tag}" if out else f"{prefix}{tag}"


SHEETS: tuple[Sheet, ...] = (
    Sheet(
        "careers.csv",
        "careers",
        "career_id",
        "career",
        _career,
        refs=(
            Ref("course_ids", ("course",)),
            Ref("exam_ids", ("exam",)),
            Ref("skill_ids", ("skill",)),
        ),
        array_cols=("eligible_12th_groups", "course_ids", "exam_ids", "skill_ids", "subjects_used"),
        text_cols=(
            "title",
            "what_the_work_is",
            "a_day_in_the_job",
            "typical_start",
            "years_until_earning",
        ),
        required=(
            "career_id",
            "title",
            "main_area",
            "second_area",
            "eligible_12th_groups",
            "what_the_work_is",
            "a_day_in_the_job",
            "typical_start",
            "years_until_earning",
            "nco_code",
            "course_ids",
            "exam_ids",
            "skill_ids",
            "subjects_used",
            "tie_priority",
        ),
    ),
    Sheet(
        "career_aliases.csv",
        "career_aliases",
        "alias_id",
        "alias",
        _alias,
        refs=(Ref("maps_to_career_ids", ("career",)),),
        array_cols=("maps_to_career_ids",),
        text_cols=("alias_text", "note"),
        required=("alias_id", "alias_text", "maps_to_career_ids", "note"),
    ),
    Sheet(
        "courses.csv",
        "courses",
        "course_id",
        "course",
        _course,
        refs=(Ref("entrance_exam_ids", ("exam",)),),
        array_cols=("eligible_12th_groups", "entrance_exam_ids"),
        text_cols=("name", "level", "duration_years"),
        required=(
            "course_id",
            "name",
            "level",
            "duration_years",
            "eligible_12th_groups",
            "entrance_exam_ids",
            "regulator_or_body",
        ),
    ),
    Sheet(
        "entrance_exams.csv",
        "entrance_exams",
        "exam_id",
        "exam",
        _exam,
        text_cols=(
            "name",
            "used_for",
            "subjects_tested",
            "eligibility_basics",
            "dates_note",
            "student_answer",
        ),
        required=(
            "exam_id",
            "name",
            "conducting_body",
            "used_for",
            "subjects_tested",
            "eligibility_basics",
            "dates_note",
            "kind",
            "high_competition",
            "student_answer",
        ),
    ),
    Sheet(
        "pathway_steps.csv",
        "pathway_steps",
        "step_id",
        "step",
        _step,
        refs=(
            Ref("career_id", ("career",)),
            Ref("course_or_skill_ids", ("course", "skill")),
            Ref("exam_ids", ("exam",)),
        ),
        array_cols=("course_or_skill_ids", "exam_ids"),
        text_cols=("title", "text"),
        required=(
            "step_id",
            "career_id",
            "step_no",
            "step_type",
            "title",
            "text",
            "course_or_skill_ids",
            "exam_ids",
        ),
        # The next_3_months_stage1/2 rows (step_no 101+) copy action_templates.csv line for line.
        skip=lambda r: r.get("step_type", "").startswith("next_3_months_"),
    ),
    Sheet(
        "skills.csv",
        "skills",
        "skill_id",
        "skill",
        _skill,
        text_cols=("name", "where_to_learn"),
        required=("skill_id", "name", "interest_area", "where_to_learn"),
    ),
    Sheet(
        "deep_dive_sets.csv",
        "deep_dive_sets",
        "question_id",
        "question",
        _deep_dive,
        dropped=("old_concern_tag",),
        refs=(Ref("career_id", ("career",)),),
        array_cols=("options",),
        text_cols=("question", "options"),
        required=("question_id", "career_id", "q_no", "question", "options", "concern_tag"),
    ),
    Sheet(
        "action_templates.csv",
        "action_templates",
        "action_id",
        "action",
        _action,
        refs=(Ref("career_id", ("career",)),),
        array_cols=("applies_to_stages",),
        text_cols=("text",),
        required=("action_id", "career_id", "stage", "text"),
    ),
    Sheet(
        "talk_it_over_questions.csv",
        "talk_it_over_questions",
        "question_id",
        "talk",
        _talk,
        text_cols=("text",),
        required=("question_id", "trigger", "text"),
    ),
    Sheet(
        "banned_phrases.csv",
        "banned_phrases",
        "",
        "banned",
        _banned,
        # reason describes the banned claim (e.g. "100% placement"), so it is not text-scanned.
        required=("phrase", "reason"),
        derive_id=lambda r: _slug("BP_", r.get("phrase", "")),
    ),
    Sheet(
        "distress_terms.csv",
        "distress_terms",
        "",
        "distress",
        _distress,
        required=("term", "level", "language"),
        derive_id=lambda r: _slug("DT_", r.get("term", "")),
    ),
    Sheet(
        "distress_screen_text.csv",
        "distress_screen_text",
        "id",
        "distress_screen",
        _distress_screen,
        text_cols=("text",),
        required=("id", "level", "part", "text"),
    ),
    Sheet(
        "worry_lines.csv",
        "worry_lines",
        "",
        "worry",
        _worry,
        text_cols=("label", "line", "action"),
        required=("worry_code", "label", "line", "action"),
        # No id column in the sheet: one live line per worry code, so the code is the id.
        derive_id=lambda r: "WL_" + r.get("worry_code", "").strip().upper(),
    ),
    Sheet(
        "group_subjects.csv",
        "group_subjects",
        "",
        "group_subjects",
        _group_subjects,
        array_cols=("subjects",),
        required=("group_code", "subjects"),
        derive_id=lambda r: "GS_" + r.get("group_code", "").strip().upper(),
    ),
    Sheet(
        "glossary.csv",
        "glossary",
        "",
        "glossary",
        _glossary,
        text_cols=("term", "student_answer"),
        required=("term", "student_answer"),
        derive_id=lambda r: _slug("GL_", r.get("term", "")),
    ),
)

# Sheets that have no KB table yet. Read and checked for size and encoding; nothing is written.
NOT_LOADED: dict[str, str] = {
    "careers_subjects_basis.csv": "its subjects_used already load from careers.csv; the basis "
    "text is review evidence for the fact checker, not KB content",
    "distress_test_sentences.csv": "a CI regression corpus, not a KB table",
}

# Sheets that may be absent without being an error (none today: every wave1 file is expected).
OPTIONAL: frozenset[str] = frozenset()

KIND_ORDER = tuple(s.kind for s in SHEETS)
