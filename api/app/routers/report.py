"""POST and GET /api/sessions/me/report (build the pathway and write the report; reopen it)."""

from __future__ import annotations

import csv
import json
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

from app.ai import wiring as ai_wiring
from app.conversation.store import PgConversationStore
from app.conversation.wiring import guardrail_rules, kb_service
from app.db.student import student_engine
from app.report.service import ReportContext, ReportService
from app.report.store import PgReportStore, ReportInputs
from app.report.template import Templates
from app.report.views import Report
from app.routers.quiz import quiz_service
from app.routers.sessions import _err, token_from
from app.routers.sessions import service as session_service
from app.session.service import expires_at
from app.versions import QUIZ_VERSION, RULES_VERSION

router = APIRouter()
_NO_STORE = {"Cache-Control": "no-store"}
_BUILDABLE = ("BUILDING", "REPORT", "DONE")
log = logging.getLogger(__name__)
DEV_TEMPLATE = Path(__file__).resolve().parents[1] / "report" / "dev_template.csv"


def report_templates(rows: Sequence[Mapping[str, Any]], fallback: bool) -> Templates:
    """The KB's `report_template` rows. The KB loader does not load that sheet yet, so a local
    database has none: with REPORT_TEMPLATE_FALLBACK=true the team-written sheet shipped with the
    api is used, so the report still opens in a local demo. Otherwise an empty table is an error."""
    if rows or not fallback:
        return Templates.from_rows(rows)
    log.warning("report_template is empty in the KB; using the bundled sheet")
    with open(DEV_TEMPLATE, encoding="utf-8", newline="") as fh:
        return Templates.from_rows(list(csv.DictReader(fh)))


def report_service(request: Request) -> ReportService:
    state = request.app.state
    fixed = getattr(state, "report_service", None)
    if fixed is not None:
        return fixed  # type: ignore[no-any-return]

    async def context() -> ReportContext:
        snap = await kb_service(request).current()
        prompt = state.prompts.get("report")
        pv = prompt.version if prompt is not None else "0"
        return ReportContext(
            snapshot=snap,
            kb_version=snap.version,
            rules=guardrail_rules(snap),
            templates=report_templates(
                snap.report_template, state.settings.report_template_fallback
            ),
            test_version=f"quiz@{QUIZ_VERSION}|kb@{snap.version}|rules@{RULES_VERSION}|prompts@{pv}",
            gateway=ai_wiring.gateway(state),
            prompt=prompt,
        )

    return ReportService(ProfileReportStore(request), context)


class ProfileReportStore(PgReportStore):
    """Writes the session's structured profile (conversation part + quiz part, spec 5.2) the first
    time the report needs it, once the quiz is over. Nothing else writes the `profile` row."""

    def __init__(self, request: Request) -> None:
        super().__init__(student_engine(request))
        self._request = request

    async def inputs(self, session_id: UUID) -> ReportInputs | None:
        found = await super().inputs(session_id)
        if found is not None:
            return found
        conv = await PgConversationStore(self._engine).load(session_id)
        if conv is None or conv.state.state not in _BUILDABLE:
            return None
        doc = conv.state.profile_doc()
        if not isinstance(doc.get("idea"), dict):  # skipped or "Not sure yet": no idea (spec 5.2)
            doc["idea"] = None
        doc.update(await quiz_service(self._request).profile_part(session_id))
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO profile (session_id, profile, profile_version) "
                    "VALUES (:id, CAST(:doc AS jsonb), :ver) ON CONFLICT (session_id) DO NOTHING"
                ),
                {
                    "id": session_id,
                    "doc": json.dumps(doc, ensure_ascii=False),
                    "ver": f"quiz@{QUIZ_VERSION}|rules@{RULES_VERSION}",
                },
            )
        return await super().inputs(session_id)


@router.post(
    "/api/sessions/me/report",
    tags=["report"],
    summary="Build the pathway and write the report (FR-40–46)",
    operation_id="buildReport",
    response_model=Report,
    response_model_exclude_unset=True,
    responses=_err(401, 403, 409, 410),
)
async def build_report(request: Request, response: Response) -> Any:
    row = await session_service(request).authenticate(token_from(request))
    response.headers.update(_NO_STORE)
    return await report_service(request).build(row, expires_at(row))


@router.get(
    "/api/sessions/me/report",
    tags=["report"],
    summary="Reopen the report within 7 days (FR-03, FR-48)",
    operation_id="getReport",
    response_model=Report,
    response_model_exclude_unset=True,
    responses=_err(401, 404, 410),
)
async def get_report(request: Request, response: Response) -> Any:
    row = await session_service(request).authenticate(token_from(request))
    response.headers.update(_NO_STORE)
    return await report_service(request).get(row, expires_at(row))
