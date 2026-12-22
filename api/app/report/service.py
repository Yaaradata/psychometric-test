"""Build and reopen the report (FR-40 to FR-46, FR-48; ADR-0005).

POST: the stored report if there is one (no second AI call); otherwise run the deterministic
builder on the stored profile, write the report (AI job or template, 35 s bound) and save it. The
response is shaped like `Report` in api/openapi.yaml. GET reopens it within the 7-day session.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from opentelemetry import trace

from app.ai.jobs.report import run_report
from app.ai.prompts import Prompt
from app.ai.types import ListRecorder
from app.builder.core import BuildError
from app.builder.rules import DEFAULT_RULES, RulesConfig
from app.builder.store import traced_build
from app.report.ai import SessionReportGateway
from app.report.doc import SnapshotLike, build_report_doc
from app.report.parts import PARTS, TITLES
from app.report.resolved import interest_scores, resolve_pathways
from app.report.store import ReportStore, StoredReport
from app.report.template import Templates
from app.report.writer import ReportBundle, write_report
from app.safety.errors import ApiError
from app.safety.guardrails import GuardrailRules
from app.safety.masker import mask
from app.session.store import SessionRow

_tracer = trace.get_tracer("app.report")
_log = logging.getLogger(__name__)
_BUILDABLE = ("BUILDING", "REPORT", "DONE")


class ReportContext:
    """What one request needs from the approved KB snapshot and the app wiring."""

    def __init__(
        self,
        *,
        snapshot: SnapshotLike,
        kb_version: int,
        rules: GuardrailRules,
        templates: Templates,
        test_version: str,
        gateway: Any | None,
        prompt: Any | None,
        builder_rules: RulesConfig = DEFAULT_RULES,
    ) -> None:
        self.snapshot, self.kb_version, self.rules = snapshot, kb_version, rules
        self.templates, self.test_version = templates, test_version
        self.gateway, self.prompt, self.builder_rules = gateway, prompt, builder_rules


def _stored_parts(bundle: ReportBundle) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key in PARTS:
        p = bundle.parts.get(key)
        out.append(
            {"key": key, "title": TITLES[key], "text": None if p is None else p.text,
             "ids_used": [] if p is None else list(p.ids_used)}
        )  # fmt: skip
    return out


def render(
    stored: StoredReport,
    ctx: ReportContext,
    *,
    expires_at: datetime,
    resume_code_hint: str | None = None,
) -> dict[str, Any]:
    """The `Report` body. Parts the report does not have (part3 and semester_plan) are null."""
    by_key = {p["key"]: p for p in stored.parts}
    parts: dict[str, Any] = {}
    for key in PARTS:
        p = by_key.get(key)
        parts[key] = (
            None if p is None or p["text"] is None else {"title": p["title"], "text": p["text"]}
        )
    for key in ("part3", "semester_plan"):
        parts.setdefault(key, None)
    body: dict[str, Any] = {
        "report_id": str(stored.id),
        "source": stored.source,
        "test_version": stored.test_version,
        "parts": parts,
        "container": dict(stored.container),
        "pathways": resolve_pathways(stored.container, ctx.snapshot, ctx.rules),
        "interest_scores": interest_scores(stored.profile),
        "questions": list(stored.questions),
        "ratings": {
            k: stored.ratings.get(k) for k in ("clarity_before", "clarity_after", "sounds_like_you")
        },
        "nudge": stored.nudge,
        "expires_at": expires_at.isoformat(),
    }
    if resume_code_hint:
        body["resume_code_hint"] = resume_code_hint
    return body


class ReportService:
    def __init__(self, store: ReportStore, context: Callable[[], Any]) -> None:
        self._store, self._context = store, context

    async def get(self, row: SessionRow, expires_at: datetime) -> dict[str, Any]:
        if row.state == "PAUSED_DISTRESS":
            raise ApiError(409, "SESSION_PAUSED")
        stored = await self._store.get(row.id)
        if stored is None:
            raise ApiError(404, "NOT_FOUND")
        ctx: ReportContext = await self._context()
        return render(stored, ctx, expires_at=expires_at)

    async def build(self, row: SessionRow, expires_at: datetime) -> dict[str, Any]:
        if row.state == "PAUSED_DISTRESS":
            raise ApiError(409, "SESSION_PAUSED")
        ctx: ReportContext = await self._context()
        stored = await self._store.get(row.id)
        if stored is None:
            if row.state not in _BUILDABLE:
                raise ApiError(409, "STATE_CONFLICT")
            stored = await self._make(row, ctx)
        return render(stored, ctx, expires_at=expires_at)

    async def _make(self, row: SessionRow, ctx: ReportContext) -> StoredReport:
        inputs = await self._store.inputs(row.id)
        if inputs is None:
            raise ApiError(409, "STATE_CONFLICT")
        with _tracer.start_as_current_span("report.build") as span:
            try:
                result = traced_build(
                    inputs.profile,
                    ctx.snapshot,  # type: ignore[arg-type]
                    ctx.builder_rules,
                    release=row.release,
                )
            except BuildError:
                _log.warning("report: the profile cannot be built", exc_info=False)
                raise ApiError(409, "STATE_CONFLICT") from None
            doc = build_report_doc(
                result.container,
                inputs.profile,
                ctx.snapshot,
                unknown_slots=inputs.unknown_slots,
                # The gateway refuses free text that is not MaskedText (YAA-202).
                student_questions=[mask(q) for q in inputs.student_questions],
            )
            ai = None
            prompt: Prompt | None = ctx.prompt
            if ctx.gateway is not None and prompt is not None:
                gw = SessionReportGateway(ctx.gateway, prompt, row.id, ctx.rules)
                recorder = ListRecorder()

                async def ai(  # noqa: E306 - closure bound to this session
                    d: Mapping[str, Any], tpl: Callable[[], Mapping[str, Any]]
                ) -> Any:
                    return await run_report(
                        d,
                        gateway=gw,
                        recorder=recorder,
                        rules=ctx.rules,
                        template=tpl,
                        prompt=prompt,
                    )

            bundle = await write_report(doc, templates=ctx.templates, rules=ctx.rules, ai=ai)
            span.set_attribute("report.source", bundle.source)
            return await self._store.save(
                row.id,
                result=result,
                source=bundle.source,
                test_version=ctx.test_version,
                parts=_stored_parts(bundle),
                questions=list(bundle.questions),
                nudge=bundle.nudge,
            )


__all__ = ["ReportContext", "ReportService", "render"]
