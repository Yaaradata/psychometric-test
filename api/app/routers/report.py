"""POST and GET /api/sessions/me/report (build the pathway and write the report; reopen it)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from app.ai import wiring as ai_wiring
from app.conversation.wiring import guardrail_rules, kb_service
from app.db.student import student_engine
from app.report.service import ReportContext, ReportService
from app.report.store import PgReportStore
from app.report.template import Templates
from app.report.views import Report
from app.routers.sessions import _err, token_from
from app.routers.sessions import service as session_service
from app.session.service import expires_at
from app.versions import QUIZ_VERSION, RULES_VERSION

router = APIRouter()
_NO_STORE = {"Cache-Control": "no-store"}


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
            templates=Templates.from_rows(snap.report_template),
            test_version=f"quiz@{QUIZ_VERSION}|kb@{snap.version}|rules@{RULES_VERSION}|prompts@{pv}",
            gateway=ai_wiring.gateway(state),
            prompt=prompt,
        )

    return ReportService(PgReportStore(student_engine(request)), context)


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
