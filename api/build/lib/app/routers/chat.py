"""Student chat-flow routes: answers, the distress choice (and confirm, report, nudge, see
`routers/report.py`).

Each route authenticates the token first (401/410), then hands the turn to the conversation
service, which does `client_seq` idempotency, the slot check and the distress pause. Typed text is
masked and word-list checked inside the controller before any AI call, log or store.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from app.conversation.controller import StartFresh
from app.conversation.service import ConversationService
from app.conversation.store import PgConversationStore
from app.conversation.wiring import conversation_service
from app.db.student import student_engine
from app.routers.sessions import _body, _err, _set_cookie, token_from
from app.routers.sessions import service as session_service
from app.session.service import expires_at
from app.session.views import SessionView

router = APIRouter()
_NO_STORE = {"Cache-Control": "no-store"}


class AnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_seq: int = Field(ge=1)
    slot: str = Field(max_length=64)
    input: Literal["tap", "text", "skip"]
    value: StrictStr | StrictInt | list[StrictStr] | None = None
    text: str | None = None
    """Not length-limited here: over 500 is a 422 TEXT_TOO_LONG from the controller, after the
    distress check, and is never echoed (C5, C9). The request-size limit still applies."""


class DistressResumeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    choice: Literal["continue", "start_fresh", "later"]
    client_seq: int = Field(ge=1)


async def conversation(request: Request) -> ConversationService:
    return await conversation_service(request, lambda: PgConversationStore(student_engine(request)))


@router.post(
    "/api/sessions/me/answers",
    tags=["conversation"],
    summary="Submit one answer (tap, text or skip) during STAGE / CLARITY_BEFORE / CONVERSATION",
    operation_id="submitAnswer",
    response_model=SessionView,
    response_model_exclude_none=True,
    responses=_err(401, 403, 409, 410, 413, 422),
)
async def submit_answer(request: Request, response: Response) -> SessionView:
    body: AnswerBody = await _body(request, AnswerBody)
    row = await session_service(request).authenticate(token_from(request))
    svc = await conversation(request)
    response.headers.update(_NO_STORE)
    return await svc.answer(
        row.id,
        client_seq=body.client_seq,
        slot=body.slot,
        input=body.input,
        value=body.value,
        text=body.text,
        expires_at=expires_at(row),
    )


@router.post(
    "/api/sessions/me/distress/resume",
    tags=["safety"],
    summary="Choice after a distress pause (FR-06, §4.7, C3)",
    operation_id="resumeAfterDistress",
    response_model=SessionView,
    response_model_exclude_none=True,
    responses=_err(401, 403, 409, 413),
)
async def resume_after_distress(request: Request, response: Response) -> Any:
    body: DistressResumeBody = await _body(request, DistressResumeBody)
    token = token_from(request)
    sessions = session_service(request)
    row = await sessions.authenticate(token)
    svc = await conversation(request)
    response.headers.update(_NO_STORE)
    try:
        return await svc.distress_resume(
            row.id, client_seq=body.client_seq, choice=body.choice, expires_at=expires_at(row)
        )
    except StartFresh:
        created = await sessions.create()
        await sessions.forget(token)  # the old token is revoked; its data stays until expiry
        _set_cookie(request, response, created.token)
        return created.view


@router.post(
    "/api/sessions/me/nudge",
    tags=["report"],
    summary="Answer a few more unknown slots as taps from the report (FR-49)",
    operation_id="startNudge",
    response_model=SessionView,
    response_model_exclude_none=True,
    responses=_err(401, 403, 409, 410),
)
async def start_nudge(request: Request, response: Response) -> SessionView:
    row = await session_service(request).authenticate(token_from(request))
    svc = await conversation(request)
    response.headers.update(_NO_STORE)
    return await svc.nudge(row.id, expires_at=expires_at(row))


__all__ = ["conversation", "router"]
