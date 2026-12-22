"""The report writer: input document -> the 7 parts, `source`, the nudge and the questions.

AI is optional here. With `ai=None` (flag off, breaker open, AI budget spent, or the AI job not
wired yet) the template report is returned with `source = template`. With an `ai` callable (the
`report` job of `app.ai.jobs.report`, AI5) the job gets the 30 s budget it manages itself, and this
writer still enforces the hard 35 s bound (ADR-0005): anything that goes wrong or runs late gives
the template. The report never blocks.

    ai = lambda doc, tpl: run_report(doc, gateway=g, recorder=r, rules=rules, template=tpl)
    bundle = await write_report(doc, templates=t, rules=rules, ai=ai)
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from opentelemetry import trace

from app.report.parts import (
    NUDGE_MIN_UNKNOWN,
    PARTS,
    SOURCE_AI,
    SOURCE_TEMPLATE,
    TITLES,
    Part,
)
from app.report.template import Templates, fill_template, template_filler
from app.safety.guardrails import GuardrailRules

_tracer = trace.get_tracer("app.report")
_log = logging.getLogger(__name__)
WORST_CASE_S = 35.0  # ADR-0005: 30 s + 3 s + a short template fill


class AiResult(Protocol):
    source: str
    parts: Mapping[str, Part | None]


AiReport = Callable[
    [Mapping[str, Any], Callable[[], Mapping[str, Part | None]]], Awaitable[AiResult]
]


@dataclass(frozen=True, slots=True)
class ReportBundle:
    source: str  # ai | template
    parts: Mapping[str, Part | None]
    questions: tuple[str, ...]  # "Your questions" (QF-12), masked
    nudge: bool  # FR-49
    footer: str

    def api_parts(self) -> dict[str, dict[str, str] | None]:
        """`Report.parts` of the API contract: `{title, text}` per part."""
        return {
            k: None if (p := self.parts.get(k)) is None else {"title": TITLES[k], "text": p.text}
            for k in PARTS
        }


def needs_nudge(doc: Mapping[str, Any]) -> bool:
    """FR-49: 4 or more stage slots unknown. The report is still shown in full."""
    return len(doc.get("profile_codes", {}).get("unknown_slots", ())) >= NUDGE_MIN_UNKNOWN


async def write_report(
    doc: Mapping[str, Any],
    *,
    templates: Templates,
    rules: GuardrailRules,
    ai: AiReport | None = None,
    worst_case_s: float = WORST_CASE_S,
) -> ReportBundle:
    with _tracer.start_as_current_span("report.write") as span:
        template = template_filler(doc, templates, rules)
        source, parts = SOURCE_TEMPLATE, None
        if ai is not None:
            try:
                res = await asyncio.wait_for(ai(doc, template), timeout=worst_case_s)
                source, parts = res.source, res.parts
            except Exception:  # noqa: BLE001 - the report never blocks (not BaseException)
                _log.warning("report ai failed; using the template", exc_info=False)
        if parts is None or source not in (SOURCE_AI, SOURCE_TEMPLATE):
            source, parts = SOURCE_TEMPLATE, fill_template(doc, templates, rules)
        nudge = needs_nudge(doc)
        span.set_attribute("report.source", source)
        span.set_attribute("report.nudge", nudge)
        return ReportBundle(
            source=source,
            parts=parts,
            questions=tuple(doc.get("student_questions", ())),
            nudge=nudge,
            footer=templates.footer,
        )
