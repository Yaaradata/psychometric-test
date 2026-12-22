"""Template report (YAA-70): AC-44, AC-47, AC-49 and the persona golden titles (spec 8.1, 8.3)."""

from __future__ import annotations

from typing import Any

import pytest

from app.report.doc import build_report_doc
from app.report.parts import PARTS, TOTAL_WORDS, WORD_BUDGETS
from app.report.template import TemplateError, Templates, fill_template
from app.safety.guardrails import EXAM_DATES_LINE, GuardrailRules, check_output, word_count
from tests.builder.conftest import ENGINE_PERSONAS, golden
from tests.report.conftest import TEMPLATE_SHEET, _csv, persona_doc


def container_ids(doc: dict[str, Any]) -> frozenset[str]:
    """Same walk as the AI job's container_ids (kept local so this PR needs no AI import)."""
    found: set[str] = set()

    def walk(n: Any) -> None:
        if isinstance(n, dict):
            for k, v in n.items():
                if k in ("id", "career_id", "code") and isinstance(v, str):
                    found.add(v)
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)

    walk(doc)
    found.update(doc["interests"]["worth_exploring"])
    return frozenset(found)


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_all_keys_and_presence_rules(
    name: str, docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    doc = docs[name]
    parts = fill_template(doc, templates, rules)
    assert tuple(parts) == PARTS
    assert (parts["part3"] is None) == (doc["idea"] is None)
    assert parts["semester_plan"] is None  # stage 3 is Release 2


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_every_part_passes_the_guardrails_with_the_container_ids(
    name: str, docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    """AC-44 (container = approved KB ids), AC-47 (exam line; no date, amount, cut-off, college)."""
    doc = docs[name]
    allowed = container_ids(doc)
    for key, part in fill_template(doc, templates, rules).items():
        if part is None:
            continue
        assert set(part.ids_used) <= allowed, (key, set(part.ids_used) - allowed)
        v = check_output(
            part.text,
            rules,
            max_words=WORD_BUDGETS[key],
            ids_used=part.ids_used,
            container_ids=allowed,
        )
        assert v == [], (name, key, part.text, v)


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_word_budgets_and_total(
    name: str, docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    parts = fill_template(docs[name], templates, rules)
    counts = {k: word_count(p.text) for k, p in parts.items() if p is not None}
    assert all(n <= WORD_BUDGETS[k] for k, n in counts.items()), counts
    assert sum(counts.values()) <= TOTAL_WORDS, counts


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_golden_main_and_alternative_titles_appear(
    name: str, docs: dict[str, Any], templates: Templates, rules: GuardrailRules, snapshot: Any
) -> None:
    g = golden(name)["output"]
    title = {r["id"]: r["title"] for r in snapshot.table("careers")}
    parts = fill_template(docs[name], templates, rules)
    assert parts["part4"] is not None and title[g["main_career_id"]] in parts["part4"].text
    assert parts["part5"] is not None
    for cid in g["alt_career_ids"]:
        assert title[cid] in parts["part5"].text


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_part6_has_exactly_three_actions_and_part5_two_alternatives(
    name: str, docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    doc = docs[name]
    parts = fill_template(doc, templates, rules)
    assert parts["part6"] is not None and parts["part5"] is not None
    for a in doc["next_actions"]:
        assert a["text"] in parts["part6"].text and a["id"] in parts["part6"].ids_used
    assert len(doc["next_actions"]) == 3
    assert [a["career_id"] for a in doc["alternatives"]] == golden(name)["output"]["alt_career_ids"]


def test_exam_line_is_next_to_every_exam_mention(
    docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    parts = fill_template(docs["divya"], templates, rules)  # NEET-UG is in her main pathway
    p4 = parts["part4"]
    assert p4 is not None
    assert "NEET" in p4.text and EXAM_DATES_LINE in p4.text


def test_part3_for_idea_fit_and_none_without_idea(
    docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    with_idea = [n for n, d in docs.items() if d["idea"] is not None]
    without = [n for n, d in docs.items() if d["idea"] is None]
    assert with_idea
    for n in with_idea:
        p3 = fill_template(docs[n], templates, rules)["part3"]
        assert p3 is not None and p3.text
    for n in without:
        assert fill_template(docs[n], templates, rules)["part3"] is None


def test_unmatched_idea_uses_the_not_in_our_list_row(
    docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    doc = {
        **docs["divya"],
        "idea": {
            "career_id": None,
            "title": None,
            "fit": "unmatched",
            "concerns": [],
            "unmatched_text": "space farmer",
        },
    }
    p3 = fill_template(doc, templates, rules)["part3"]
    assert p3 is not None and "isn't in our list yet" in p3.text and "space farmer" in p3.text


def test_interests_wide_and_worth_exploring_rows(
    docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    doc = {**docs["divya"], "interests": {**docs["divya"]["interests"], "interests_wide": True}}
    p2 = fill_template(doc, templates, rules)["part2"]
    assert p2 is not None and "Your interests are wide" in p2.text
    assert "Worth exploring" in p2.text


def test_unknown_slots_are_named_in_part1(
    snapshot: Any, templates: Templates, rules: GuardrailRules
) -> None:
    doc = persona_doc("divya", snapshot, unknown_slots=["education.marks_band", "subjects.hard"])
    p1 = fill_template(doc, templates, rules)["part1"]
    assert p1 is not None and "your marks" in p1.text and word_count(p1.text) <= 45


def test_all_four_unknown_slots_still_give_all_parts_and_fit_budgets(
    snapshot: Any, templates: Templates, rules: GuardrailRules
) -> None:
    """AC-49: the report keeps all 7 parts; the nudge itself is in write_report."""
    doc = persona_doc(
        "divya",
        snapshot,
        unknown_slots=["education.marks_band", "subjects.hard", "subjects.liked", "exams"],
    )
    parts = fill_template(doc, templates, rules)
    assert all(parts[f"part{n}"] is not None for n in (1, 2, 3, 4, 5, 6, 7))
    p1 = parts["part1"]
    assert p1 is not None and word_count(p1.text) <= 45


def test_doc_ids_all_resolve_to_snapshot_rows(docs: dict[str, Any], snapshot: Any) -> None:
    """AC-44: nothing in the document is outside the approved KB rows."""
    ids = {
        r["id"]
        for t in (
            "careers",
            "courses",
            "entrance_exams",
            "pathway_steps",
            "action_templates",
            "worry_lines",
            "talk_it_over_questions",
        )
        for r in snapshot.table(t)
    }
    for d in docs.values():
        walk = [d["main"]["career_id"], *(s["id"] for s in d["main"]["steps"])]
        walk += [x["id"] for k in ("next_actions", "worry_lines", "talk_it_over") for x in d[k]]
        walk += [a["career_id"] for a in d["alternatives"]]
        walk += [e["id"] for e in d["main"]["exams"]] + [c["id"] for c in d["main"]["courses"]]
        assert set(walk) <= ids


def test_unknown_container_ids_are_dropped_not_invented(snapshot: Any) -> None:
    from app.builder import build

    g = golden("divya")["input"]["profile"]
    c = dict(build(g, snapshot).container)
    c["next_actions"] = [*c["next_actions"], "ACT_NOT_IN_KB"]
    doc = build_report_doc(c, g, snapshot)
    assert len(doc["next_actions"]) == 3


def test_template_sheet_validation() -> None:
    rows = _csv(TEMPLATE_SHEET)
    Templates.from_rows(rows)
    with pytest.raises(TemplateError):
        Templates.from_rows([r for r in rows if not r["part"].startswith("4_")])
    with pytest.raises(TemplateError):
        Templates.from_rows(
            [*rows, {"part": "1_about", "condition": "always", "template_text": "{nope}"}]
        )
    bad = [
        dict(r, template_text="Look up the dates.") if r["part"] == "exam_line" else r for r in rows
    ]
    with pytest.raises(TemplateError):
        Templates.from_rows(bad)


def test_db_shaped_rows_with_part_no_work(templates: Templates) -> None:
    rows = [
        {"part_no": 1, "template_text": "You are {stage_words}{group_words}."},
        {"part_no": 2, "template_text": "You enjoy {top_area_1} most, followed by {top_area_2}."},
        {"part_no": 4, "template_text": "Main pathway: {main_title}. {main_steps}"},
        {"part_no": 5, "template_text": "Two other pathways: {alt1_title} and {alt2_title}."},
        {"part_no": 6, "template_text": "Your next 3 months: {action_1} {action_2} {action_3}"},
        {"part_no": 7, "template_text": "Talk it over: {talk_questions}"},
    ]
    assert len(Templates.from_rows(rows).rows) == 6


def test_exam_line_appears_once_per_exam_sentence(
    docs: dict[str, Any], templates: Templates, rules: GuardrailRules
) -> None:
    """The KB step already ends with the line; the code's line replaces it, not doubles it."""
    p4 = fill_template(docs["divya"], templates, rules)["part4"]
    assert p4 is not None
    assert p4.text.count(EXAM_DATES_LINE) == p4.text.count("NEET")


def test_exams_named_in_shown_steps_are_in_the_container(
    docs: dict[str, Any], snapshot: Any
) -> None:
    """An alternative's approved step "Prepare for CUET (UG)" puts that exam in the container, so
    an AI report that repeats the step passes the KB-title check (found on the owner's laptop)."""
    import re

    exams = {str(r["name"]): str(r["id"]) for r in snapshot.table("entrance_exams")}
    checked = 0
    for d in docs.values():
        ids = container_ids(d)
        for block in (d["main"], *d["alternatives"]):
            text = " ".join(s["text"] for s in block["steps"])
            for name, eid in exams.items():
                if re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", text):
                    assert eid in ids, (block["career_id"], name)
                    assert eid in {e["id"] for e in block["exams"]}
                    checked += 1
    assert checked > 0
