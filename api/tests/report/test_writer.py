"""Report writer: source, the 35 s bound, the nudge, "Your questions" (AC-45, AC-49, FR-49)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from app.report.parts import Part
from app.report.template import Templates, fill_template
from app.report.writer import WORST_CASE_S, write_report
from app.safety.guardrails import GuardrailRules
from tests.report.conftest import persona_doc

ALL4 = ["education.marks_band", "subjects.hard", "subjects.liked", "exams"]


@dataclass
class Res:
    source: str
    parts: Mapping[str, Part | None]


def test_worst_case_is_the_35_second_bound() -> None:
    assert WORST_CASE_S == 35.0


async def test_no_ai_gives_the_template_with_source_template(
    snapshot: Any, templates: Templates, rules: GuardrailRules
) -> None:
    doc = persona_doc("divya", snapshot, student_questions=["What is NEET?"])
    b = await write_report(doc, templates=templates, rules=rules)
    assert b.source == "template"
    assert b.parts == fill_template(doc, templates, rules)
    assert b.questions == ("What is NEET?",)
    assert b.footer.startswith("Facts come from our checked")
    api = b.api_parts()
    assert api["part4"] is not None and api["part4"]["title"] == "Your main pathway"
    assert api["semester_plan"] is None


async def test_ai_that_never_answers_gives_the_same_template_within_the_bound(
    snapshot: Any, templates: Templates, rules: GuardrailRules
) -> None:
    """AC-45 (writer side): a stuck report job cannot hold the student past the bound; the
    template comes from the same document."""
    doc = persona_doc("divya", snapshot)

    async def stuck(d: Mapping[str, Any], t: Callable[[], Mapping[str, Part | None]]) -> Res:
        await asyncio.sleep(30)
        return Res("ai", t())

    t0 = time.monotonic()
    b = await write_report(doc, templates=templates, rules=rules, ai=stuck, worst_case_s=0.05)
    assert time.monotonic() - t0 < 2
    assert b.source == "template"
    assert b.parts == fill_template(doc, templates, rules)


async def test_ai_error_gives_the_template(
    snapshot: Any, templates: Templates, rules: GuardrailRules
) -> None:
    async def boom(d: Mapping[str, Any], t: Callable[[], Mapping[str, Part | None]]) -> Res:
        raise RuntimeError("gateway down")

    b = await write_report(
        persona_doc("arjun", snapshot), templates=templates, rules=rules, ai=boom
    )
    assert b.source == "template"


async def test_ai_result_is_used_with_its_source_and_gets_the_template_hook(
    snapshot: Any, templates: Templates, rules: GuardrailRules
) -> None:
    doc = persona_doc("meena", snapshot)
    seen: dict[str, Any] = {}

    async def ai(d: Mapping[str, Any], t: Callable[[], Mapping[str, Part | None]]) -> Res:
        seen["doc"], seen["template"] = d, t()
        return Res("ai", seen["template"])

    b = await write_report(doc, templates=templates, rules=rules, ai=ai)
    assert b.source == "ai" and seen["doc"] is doc
    assert seen["template"] == fill_template(doc, templates, rules)


async def test_nudge_at_four_unknown_slots_and_all_parts_still_shown(
    snapshot: Any, templates: Templates, rules: GuardrailRules
) -> None:
    """AC-49."""
    b = await write_report(
        persona_doc("divya", snapshot, unknown_slots=ALL4), templates=templates, rules=rules
    )
    assert b.nudge is True
    assert all(b.parts[f"part{n}"] is not None for n in (1, 2, 3, 4, 5, 6, 7))


async def test_no_nudge_below_four(
    snapshot: Any, templates: Templates, rules: GuardrailRules
) -> None:
    b = await write_report(
        persona_doc("divya", snapshot, unknown_slots=ALL4[:3]), templates=templates, rules=rules
    )
    assert b.nudge is False
