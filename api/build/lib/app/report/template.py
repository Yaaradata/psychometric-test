"""Fill the approved `report_template` rows from the report input document (spec 8.3, FR-44).

`fill_template(doc, templates, rules)` is the fallback the AI `report` job calls when the model
call fails, times out twice or returns invalid output (ADR-0005). It is synchronous, does no I/O,
and uses only the document, so the facts are exactly the container's. Output goes through
`insert_exam_dates_line` (FR-45), and a part is trimmed (never padded) to fit its word budget.

Template rows come from the KB `report_template` table or sheet: `part` ("1_about" ... "7_talk",
"exam_line", "footer") or `part_no` (1-7), a `condition`, and `template_text`. Rows of one part are
used in the order given.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.report.parts import PARTS, TOTAL_WORDS, Part
from app.report.words import (
    GROUP_WORDS,
    SLOT_WORDS,
    SOURCE_WORDS,
    STAGE_WORDS,
    join_words,
)
from app.safety.guardrails import (
    EXAM_DATES_LINE,
    GuardrailRules,
    insert_exam_dates_line,
    word_count,
)

_PART_KEYS = {
    "1_about": 1,
    "2_enjoy": 2,
    "3_idea": 3,
    "4_main": 4,
    "5_alts": 5,
    "6_next": 6,
    "7_talk": 7,
}
_OWN_LINE = re.compile(r"\s*Check the official website for this year['\u2019]s dates\.?", re.I)
_SLOT = re.compile(r"\{([a-z0-9_]+)\}")
_CONDITIONS = frozenset(
    {
        "always",
        "has_idea",
        "has_worries",
        "has_unknowns",
        "interests_wide",
        "worth_exploring",
        "fit_strong",
        "fit_partial",
        "fit_low",
        "unmatched",
        "per_exam",
    }
)
KNOWN_SLOTS = frozenset(
    {
        "stage_words",
        "group_words",
        "idea_title",
        "idea_source_words",
        "worry_words",
        "unknown_words",
        "top_area_1",
        "top_area_2",
        "worth_exploring",
        "concern_words",
        "idea_text",
        "main_title",
        "main_steps",
        "alt1_title",
        "alt1_steps",
        "alt2_title",
        "alt2_steps",
        "action_1",
        "action_2",
        "action_3",
        "worry_lines",
        "talk_questions",
    }
)


class TemplateError(ValueError):
    """The template rows are not usable: caught when they are loaded, not when a student waits."""


@dataclass(frozen=True, slots=True)
class TemplateRow:
    part: int
    condition: str
    text: str


@dataclass(frozen=True, slots=True)
class Templates:
    rows: tuple[TemplateRow, ...]
    footer: str

    @classmethod
    def from_rows(cls, rows: Sequence[Mapping[str, Any]]) -> Templates:
        out: list[TemplateRow] = []
        footer = ""
        exam_line = ""
        for r in rows:
            text = str(r.get("template_text") or "").strip()
            key = r.get("part")
            if key == "footer":
                footer = text
                continue
            if key == "exam_line":
                exam_line = text
                continue
            if key in _PART_KEYS:
                no = _PART_KEYS[str(key)]
            elif r.get("part_no") is not None:
                no = int(r["part_no"])
            else:
                raise TemplateError(f"template row has no part: {key!r}")
            cond = str(r.get("condition") or "always")
            if cond not in _CONDITIONS:
                raise TemplateError(f"unknown template condition {cond!r}")
            unknown = set(_SLOT.findall(text)) - KNOWN_SLOTS
            if unknown:
                raise TemplateError(f"unknown template slots {sorted(unknown)}")
            out.append(TemplateRow(no, cond, text))
        missing = {1, 2, 4, 5, 6, 7} - {x.part for x in out}
        if missing:
            raise TemplateError(f"no template rows for parts {sorted(missing)}")
        if exam_line and re.sub(r"\W+", "", exam_line.lower()) != re.sub(
            r"\W+", "", EXAM_DATES_LINE.lower()
        ):
            raise TemplateError("exam_line row differs from the fixed exam dates line")
        return cls(tuple(out), footer)

    def for_part(self, no: int) -> list[TemplateRow]:
        return [r for r in self.rows if r.part == no]


# ------------------------------------------------------------------ slots


def _pick(items: Sequence[Any], n: int) -> list[Any]:
    """The first n-1 and the last, so a trimmed route still starts today and ends at the job."""
    if n >= len(items):
        return list(items)
    if n <= 0:
        return []
    if n == 1:
        return [items[0]]
    return [*items[: n - 1], items[-1]]


@dataclass(slots=True)
class _Lists:
    """Slots whose item count can shrink to fit a budget: slot -> (items, floor)."""

    items: dict[str, list[tuple[str, str | None]]]  # slot -> [(text, id)]
    floor: dict[str, int]
    count: dict[str, int]

    def value(self, slot: str) -> tuple[str, list[str]]:
        chosen = _pick(self.items[slot], self.count[slot])
        return " ".join(t for t, _ in chosen), [i for _, i in chosen if i]


def _cond_ok(c: str, doc: Mapping[str, Any]) -> bool:
    idea = doc.get("idea")
    codes = doc.get("profile_codes", {})
    ints = doc.get("interests", {})
    return {
        "always": True,
        "has_idea": bool(idea and idea.get("career_id")),
        "has_worries": bool(codes.get("worries")),
        "has_unknowns": bool(codes.get("unknown_slots")),
        "interests_wide": bool(ints.get("interests_wide")),
        "worth_exploring": bool(ints.get("worth_labels")),
        "fit_strong": bool(idea and idea.get("fit") == "strong"),
        "fit_partial": bool(idea and idea.get("fit") == "partial"),
        "fit_low": bool(idea and idea.get("fit") == "low"),
        "unmatched": bool(idea and idea.get("fit") == "unmatched"),
        "per_exam": False,
    }[c]


def _sentence_free(text: str, slot: str) -> str:
    """Drop the sentence that holds an empty slot, so no half sentence is shown."""
    return re.sub(rf"[^.!?]*\{{{slot}\}}[^.!?]*[.!?]\s*", "", text)


def _fill(text: str, slots: Mapping[str, str]) -> str:
    text = text.replace(", followed by {top_area_2}", "") if not slots.get("top_area_2") else text
    for name in set(_SLOT.findall(text)):
        if not slots.get(name):
            text = _sentence_free(text, name)
    return re.sub(r"\s+", " ", _SLOT.sub(lambda m: slots[m.group(1)], text)).strip()


def _words(doc: Mapping[str, Any], part: int) -> tuple[dict[str, str], _Lists]:
    """Scalar slots for the part, and the shrinkable lists."""
    codes = doc.get("profile_codes", {})
    ints = doc.get("interests", {})
    idea = doc.get("idea") or {}
    main = doc.get("main", {})
    alts = doc.get("alternatives", [])
    top = [t["label"] for t in ints.get("top", [])]
    s: dict[str, str] = {
        "stage_words": STAGE_WORDS.get(str(doc.get("stage")), "a student"),
        "group_words": (
            ", " + GROUP_WORDS[codes["group"]] if codes.get("group") in GROUP_WORDS else ""
        ),
        "idea_title": str(idea.get("title") or ""),
        "idea_source_words": SOURCE_WORDS.get(str(codes.get("idea_source")), ""),
        "idea_text": str(idea.get("unmatched_text") or ""),
        "top_area_1": top[0] if top else "",
        "top_area_2": top[1] if len(top) > 1 else "",
        "main_title": str(main.get("title") or ""),
        "alt1_title": str(alts[0]["title"]) if len(alts) > 0 else "",
        "alt2_title": str(alts[1]["title"]) if len(alts) > 1 else "",
    }
    acts = doc.get("next_actions", [])
    for n in (1, 2, 3):
        s[f"action_{n}"] = str(acts[n - 1]["text"]) if len(acts) >= n else ""
    lists: dict[str, list[tuple[str, str | None]]] = {
        "main_steps": [(x["text"], x["id"]) for x in main.get("steps", [])],
        "alt1_steps": [(x["text"], x["id"]) for x in alts[0].get("steps", [])] if alts else [],
        "alt2_steps": [(x["text"], x["id"]) for x in alts[1].get("steps", [])]
        if len(alts) > 1
        else [],
        "worry_lines": [(x["text"], x["id"]) for x in doc.get("worry_lines", [])],
        "talk_questions": [(x["text"], x["id"]) for x in doc.get("talk_it_over", [])],
        "worry_words": [(w.lower(), None) for w in codes.get("worry_labels", [])],
        "unknown_words": [
            (SLOT_WORDS[u], None) for u in codes.get("unknown_slots", []) if u in SLOT_WORDS
        ],
        "concern_words": [(c["text"], None) for c in idea.get("concerns", [])],
        "worth_exploring": [(w, None) for w in ints.get("worth_labels", [])],
    }
    floor = {"main_steps": 1, "talk_questions": 2, "worry_words": 1, "unknown_words": 1}
    floor.update({k: 0 for k in lists if k not in floor})
    return s, _Lists(lists, floor, {k: len(v) for k, v in lists.items()})


_JOINED = {"worry_words", "unknown_words", "concern_words", "worth_exploring"}


def _render(
    rows: list[TemplateRow],
    doc: Mapping[str, Any],
    part: int,
    lists: _Lists,
    scalar: Mapping[str, str],
) -> tuple[str, list[str]]:
    slots = dict(scalar)
    used: list[str] = []
    for name in lists.items:
        chosen = _pick(lists.items[name], lists.count[name])
        if name in _JOINED:
            slots[name] = join_words([t for t, _ in chosen])
        else:
            slots[name] = " ".join(t for t, _ in chosen)
            used += [i for _, i in chosen if i]
    texts = [_fill(r.text, slots) for r in rows]
    return " ".join(t for t in texts if t), used


def _shrink(lists: _Lists, slots: Sequence[str]) -> bool:
    """Drop one item from the longest list that can still shrink. False when none can."""
    cand = [s for s in slots if lists.count[s] > lists.floor[s]]
    if not cand:
        return False
    lists.count[max(cand, key=lambda s: (lists.count[s], slots.index(s)))] -= 1
    return True


def _fit(
    rows: list[TemplateRow], doc: Mapping[str, Any], part: int, budget: int, rules: GuardrailRules
) -> tuple[str, list[str]]:
    scalar, lists = _words(doc, part)
    used_slots = [s for s in lists.items if any(f"{{{s}}}" in r.text for r in rows)]
    # Lists no row uses must not hide ids: only count what the rows name.
    lists.items = {s: lists.items[s] for s in used_slots}
    lists.count = {s: lists.count[s] for s in used_slots}
    while True:
        raw, used = _render(rows, doc, part, lists, scalar)
        # Approved step texts carry their own dates line; take it out so the one the code adds
        # sits next to the exam mention, once.
        raw = _OWN_LINE.sub("", raw)
        text = insert_exam_dates_line(re.sub(r"\s+", " ", raw).strip(), rules.exam_names)
        if word_count(text) <= budget or not _shrink(lists, used_slots):
            return text, used


# ------------------------------------------------------------------ the report


def _ids_for(part: int, doc: Mapping[str, Any], used: list[str], text: str) -> list[str]:
    main = doc.get("main", {})
    if part == 2:
        return [t["code"] for t in doc.get("interests", {}).get("top", [])[:2]]
    if part == 3:
        cid = (doc.get("idea") or {}).get("career_id")
        return [cid] if cid else []
    if part == 4:
        exams = [e["id"] for e in main.get("exams", []) if e["name"] in text]
        return [main["career_id"], *used, *exams]
    if part == 5:
        return [a["career_id"] for a in doc.get("alternatives", [])] + used
    if part == 6:
        return [a["id"] for a in doc.get("next_actions", [])] + used
    return used


def fill_template(
    doc: Mapping[str, Any], templates: Templates, rules: GuardrailRules
) -> dict[str, Part | None]:
    """The template report for `doc`: all 8 keys of PARTS; part3 is None only without an idea and
    semester_plan only when the document has none. Never raises for a document the builder made."""
    budgets: Mapping[str, int] = doc["word_budgets"]

    def make(no: int, budget: int) -> Part:
        rows = [r for r in templates.for_part(no) if _cond_ok(r.condition, doc)]
        if no == 3:  # one fit row only
            rows = rows[:1]
        text, used = _fit(rows, doc, no, budget, rules)
        return Part(text=text, ids_used=list(dict.fromkeys(_ids_for(no, doc, used, text))))

    parts: dict[str, Part | None] = {}
    for no in range(1, 8):
        name = f"part{no}"
        parts[name] = None if no == 3 and doc.get("idea") is None else make(no, budgets[name])
    total = sum(word_count(p.text) for k, p in parts.items() if p is not None)
    if total > TOTAL_WORDS:  # parts 1-7 may not all be full: the long route gives way (8.1)
        p4 = parts["part4"]
        assert p4 is not None
        parts["part4"] = make(4, max(word_count(p4.text) - (total - TOTAL_WORDS), 1))
    sp = doc.get("semester_plan")
    parts["semester_plan"] = (
        None if sp is None else Part(text=str(sp.get("text", "")), ids_used=list(sp.get("ids", [])))
    )
    return {k: parts[k] for k in PARTS}


def template_filler(
    doc: Mapping[str, Any], templates: Templates, rules: GuardrailRules
) -> Callable[[], dict[str, Part | None]]:
    """The `template=` hook for `run_report`: `() -> parts`, bound to one document."""
    return lambda: fill_template(doc, templates, rules)
