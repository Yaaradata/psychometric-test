"""Student session routes: create, resume by code, current state, New student, Continue.

Token: cookie `cg_session` (HttpOnly, SameSite=Lax, Path=/api, Secure per COOKIE_SECURE), or the
`X-Session` header outside prod (RequestSafetyMiddleware already refuses that header in prod).
The resume code is only read from a POST body and only returned once, by POST /api/sessions.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.db.student import student_engine
from app.ratelimit import PgRateLimitStore, RateLimiter
from app.safety.errors import ApiError
from app.session.clock import SESSION_TTL, utcnow
from app.session.service import SessionService, build_view, expires_at
from app.session.store import PgSessionStore
from app.session.views import ErrorEnvelope, SessionCreated, SessionView

log = logging.getLogger(__name__)

router = APIRouter()
COOKIE = "cg_session"
_MAX_AGE = int(SESSION_TTL.total_seconds())
_NO_STORE = {"Cache-Control": "no-store"}
_CONVERSATION_STATES = frozenset({"NEW", "STAGE", "CLARITY_BEFORE", "CONVERSATION", "CONFIRMATION"})
_QUIZ_STATES = frozenset({"QUIZ", "TIE_BREAK", "REALITY_CHECK"})


def _err(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {c: {"model": ErrorEnvelope, "description": "Error"} for c in codes}


def service(request: Request) -> SessionService:
    """Built once per app and kept on `app.state` (tests replace the store and clock)."""
    state = request.app.state
    if getattr(state, "session_service", None) is None:
        state.session_service = SessionService(
            PgSessionStore(student_engine(request)), state.settings, utcnow
        )
    return state.session_service  # type: ignore[no-any-return]


def limiter(request: Request) -> RateLimiter:
    """Built once per app on `app.state` (tests replace the store and clock)."""
    state = request.app.state
    if getattr(state, "rate_limiter", None) is None:
        state.rate_limiter = RateLimiter(
            PgRateLimitStore(student_engine(request)), state.settings, utcnow
        )
    return state.rate_limiter  # type: ignore[no-any-return]


def client_ip_of(request: Request) -> str | None:
    """The IP the middleware resolved (one trusted proxy hop only, C8), or None if unknown."""
    ip = request.scope.get("state", {}).get("client_ip")
    return ip if isinstance(ip, str) else None


def _limited(code: str, retry_after: int) -> ApiError:
    err = ApiError(429, code)
    err.headers = {"Retry-After": str(retry_after)}
    return err


def token_from(request: Request) -> str | None:
    cookie = request.cookies.get(COOKIE)
    if cookie:
        return cookie
    if request.app.state.settings.app_env != "prod":
        return request.headers.get("x-session")
    return None


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=_MAX_AGE,
        path="/api",
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="lax",
    )


class ResumeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=32)


class ContinueBody(BaseModel):
    client_seq: int = Field(ge=1)


async def _body(request: Request, model: type[BaseModel]) -> Any:
    """Parse JSON ourselves so a bad body is a non-echoing 422 in the contract's shape."""
    try:
        return model.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        fields = []
        if isinstance(exc, ValidationError):
            fields = [
                {"path": ".".join(str(p) for p in e["loc"] if p != "*")[:64], "type": e["type"]}
                for e in exc.errors()
            ]
        raise ApiError(422, "VALIDATION_ERROR", {"fields": fields}) from None


@router.post(
    "/api/sessions",
    tags=["session"],
    summary="Create an anonymous session (FR-01, FR-04)",
    operation_id="createSession",
    status_code=201,
    response_model=SessionCreated,
    response_model_exclude_none=True,
    responses=_err(429),
)
async def create_session(request: Request, response: Response) -> SessionCreated:
    decision = await limiter(request).session_create(client_ip_of(request))
    if not decision.allowed:
        raise _limited("RATE_LIMITED", decision.retry_after)
    created = await service(request).create()
    response.headers.update(_NO_STORE)
    _set_cookie(request, response, created.token)
    return SessionCreated(
        resume_code=created.code, expires_at=created.expires_at, view=created.view
    )


@router.post(
    "/api/sessions/resume",
    tags=["session"],
    summary="Resume on any browser with the 6-character code (FR-03, FR-04, FR-06)",
    operation_id="resumeSession",
    response_model=SessionView,
    response_model_exclude_none=True,
    responses=_err(404, 410, 422, 429),
)
async def resume_session(request: Request, response: Response) -> SessionView:
    # The limiter runs first, before the body is read and before any code lookup (S1). Every
    # answer except a right code (200, or 410 for a right code on an expired session) counts
    # as a wrong try.
    lim, ip = limiter(request), client_ip_of(request)
    attempt = await lim.resume_attempt(ip)
    if not attempt.allowed:
        raise _limited("RESUME_LOCKED", attempt.retry_after)
    try:
        body: ResumeBody = await _body(request, ResumeBody)
        resumed = await service(request).resume(body.code)
    except ApiError as exc:
        try:
            if exc.code == "SESSION_EXPIRED":
                await lim.resume_ok(ip, attempt)
            else:
                await lim.resume_wrong(ip, attempt)
        except Exception as store_exc:
            # A limiter write must not turn the student's answer (e.g. 404 INVALID_CODE) into a
            # 500. Log the class only: no IP, no code, no SQL parameters.
            log.error("rate limiter write failed on resume: %s", type(store_exc).__name__)
        raise
    except BaseException:
        await lim.resume_ok(ip, attempt)  # our own failure (e.g. DB down) is not the student's try
        raise
    await lim.resume_ok(ip, attempt)
    response.headers.update(_NO_STORE)
    _set_cookie(request, response, resumed.token)
    return resumed.view


@router.get(
    "/api/sessions/me",
    tags=["session"],
    summary="Current state and the step to show (FR-03, FR-06)",
    operation_id="getMySession",
    response_model=SessionView,
    response_model_exclude_none=True,
    responses=_err(401, 410),
)
async def get_my_session(request: Request, response: Response) -> SessionView:
    response.headers.update(_NO_STORE)
    sessions = service(request)
    row = await sessions.authenticate(token_from(request))
    if row.state == "PAUSED_DISTRESS":
        # The conversation view carries the approved distress text and, after a self_harm pause,
        # arms "continue" for this one fresh GET (C3).
        from app.routers.chat import conversation  # noqa: PLC0415 - chat imports this module

        return await (await conversation(request)).me(row.id, expires_at=expires_at(row))
    return build_view(row, welcome_back=True)


@router.delete(
    "/api/sessions/me",
    tags=["session"],
    summary="New student on a shared device (FR-05, C4)",
    operation_id="forgetMySession",
    status_code=204,
    responses={**_err(403), 204: {"description": "Revoked and cleared"}},
)
async def forget_my_session(request: Request) -> Response:
    await service(request).forget(token_from(request))
    response = Response(status_code=204, headers=_NO_STORE)
    response.delete_cookie(
        COOKIE,
        path="/api",
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="lax",
    )
    return response


@router.post(
    "/api/sessions/me/continue",
    tags=["session"],
    summary="Tap Continue after welcome-back or a stress pause (FR-06)",
    operation_id="continueSession",
    response_model=SessionView,
    response_model_exclude_none=True,
    responses=_err(401, 403, 409, 410, 413),
)
async def continue_session(request: Request) -> SessionView:
    body: ContinueBody = await _body(request, ContinueBody)
    token = token_from(request)
    view = await service(request).continue_(token, body.client_seq)
    if view.state in _QUIZ_STATES:
        # The quiz owns its step: Continue mid-quiz hands back the next item, tie-breaker or
        # reality check, so the quiz screen resumes where the student left off.
        from app.routers.quiz import quiz_service  # noqa: PLC0415 - quiz imports this module

        quiz = await quiz_service(request).current(token)
        return quiz.model_copy(update={"replayed": view.replayed, "last_seq": view.last_seq})
    if view.state not in _CONVERSATION_STATES:
        return view
    # The conversation owns the step (options, wording, progress): Continue on a NEW session
    # hands back the stage question, so the first /me/answers is reachable (YAA-189).
    from app.routers.chat import conversation  # noqa: PLC0415 - chat imports this module

    row = await service(request).authenticate(token)
    own = await (await conversation(request)).me(row.id, expires_at=expires_at(row))
    return own.model_copy(update={"replayed": view.replayed, "last_seq": view.last_seq})
