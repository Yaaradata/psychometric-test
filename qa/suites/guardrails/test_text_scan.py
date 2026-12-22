"""G-08: guardrail text scan over the student-facing text that exists on main.

Every student-facing KB string and every app string goes through `check_output`. Templates,
prompts and golden reports are added here as their modules merge (the scan list below).

Known findings are listed with the bug that tracks them. The test fails on any new finding and
also when a known one is fixed, so the entry gets removed.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from app.safety.guardrails import GuardrailRules, check_output

ROOT = Path(__file__).resolve().parents[3]
KB = ROOT / "content" / "wave1"

# file -> student-facing columns
KB_TEXT_COLUMNS = {
    "action_templates.csv": ["text"],
    "worry_lines.csv": ["line", "action"],
    "talk_it_over_questions.csv": ["text"],
    "glossary.csv": ["student_answer"],
    "careers.csv": ["what_the_work_is", "a_day_in_the_job"],
    "pathway_steps.csv": ["text"],
    "deep_dive_sets.csv": ["question"],
}

# (file, row id column value) -> violation codes. See the [Bug] task for IISER.
KNOWN_FINDINGS: dict[tuple[str, str], set[str]] = {
    ("action_templates.csv", "ACT_RESEARCH_SCI_STU_2"): {"college:IISER"},
    ("action_templates.csv", "ACT_RESEARCH_SCI_FIN_1"): {"college:IISER"},
    ("pathway_steps.csv", "CA_RESEARCH_SCI_N12"): {"college:IISER"},
    ("pathway_steps.csv", "CA_RESEARCH_SCI_N21"): {"college:IISER"},
}


def _rows(name: str) -> list[dict[str, str]]:
    with open(KB / name, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="module")
def scan_rules() -> GuardrailRules:
    banned = tuple(r["phrase"] for r in _rows("banned_phrases.csv"))
    exams = tuple(r["name"] for r in _rows("entrance_exams.csv"))
    return GuardrailRules(banned_phrases=banned, exam_names=exams)


def _found(rules: GuardrailRules) -> dict[tuple[str, str], set[str]]:
    found: dict[tuple[str, str], set[str]] = {}
    for name, cols in KB_TEXT_COLUMNS.items():
        for row in _rows(name):
            row_id = next(iter(row.values()))
            for col in cols:
                codes = {
                    str(v)
                    for v in check_output(row[col], rules, container_ids=())
                    # the exam dates line is added at render time (insert_exam_dates_line)
                    if v.code != "exam_line"
                }
                if codes:
                    found.setdefault((name, row_id), set()).update(codes)
    return found


@pytest.mark.gate("G-08")
def test_scan_covers_a_real_amount_of_text() -> None:
    total = sum(len(_rows(n)) * len(c) for n, c in KB_TEXT_COLUMNS.items())
    assert total > 1000


@pytest.mark.gate("G-08")
def test_kb_text_has_no_banned_phrases_dates_fees_salaries_cutoffs_or_colleges(
    scan_rules: GuardrailRules,
) -> None:
    assert _found(scan_rules) == KNOWN_FINDINGS


def _strings(node: object) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for v in node.values() for s in _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return []


@pytest.mark.gate("G-08")
def test_app_strings_pass_the_guardrails(scan_rules: GuardrailRules) -> None:
    strings = _strings(json.loads((ROOT / "app" / "strings" / "en.json").read_text("utf-8")))
    assert strings
    bad = {s: [str(v) for v in check_output(s, scan_rules, container_ids=())] for s in strings}
    assert {s: v for s, v in bad.items() if v} == {}


@pytest.mark.gate("G-08")
def test_the_scan_really_catches_each_kind_of_violation(scan_rules: GuardrailRules) -> None:
    """Guards the scan itself: a gate that cannot fail proves nothing."""
    cases = {
        "Fees are around 2 lakh a year.": "number",
        "Apply before 15 March.": "number",
        "You need a cut-off of 180.": "number",
        "Study at Loyola.": "college",
        "Visit careers.ai for more.": "link",
        "A salary of 40000 is common.": "number",
    }
    for text, code in cases.items():
        assert code in {v.code for v in check_output(text, scan_rules, container_ids=())}, text
