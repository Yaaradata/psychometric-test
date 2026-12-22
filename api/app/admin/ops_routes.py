"""Admin ops routes (api/openapi.yaml, admin-ops + POST /api/admin/password), YAA-180.

Reuses the admin guards from `app.admin.auth` (cookie session, CSRF double-submit, `require`)
and the audit rows from `app.admin.ops`. The request-safety middleware has already enforced the
admin network, Origin and body-size rules (C5, C7, C8) before a handler runs.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncEngine

from app.admin import auth
from app.admin.auth import Admin, require
from app.admin.ops import OpsAdmin, invalid, to_csv
from app.admin.routes import parse
from app.db.admin import admin_engine
from app.safety.errors import ApiError
from app.session.clock import utcnow
from app.session.views import ErrorEnvelope

router = APIRouter(prefix="/api/admin")

_NO_STORE = {"Cache-Control": "no-store"}
_ROLE_ENUM = {"type": "string", "enum": list(auth.ROLES)}
_DT = {"type": "string", "format": "date-time"}
_STAGES = ["studying_12th", "finished_12th", "college_1_3", "final_year"]


def _err(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {c: {"model": ErrorEnvelope, "description": "Error"} for c in codes}


def _ok(schema: dict[str, Any], description: str = "OK") -> dict[int | str, dict[str, Any]]:
    return {200: {"description": description, "content": {"application/json": {"schema": schema}}}}


def _page(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["items", "next_cursor"],
        "properties": {
            "items": {"type": "array", "items": item},
            "next_cursor": {"type": ["string", "null"]},
        },
    }


_USER = {
    "type": "object",
    "required": ["username", "display_name", "roles", "disabled"],
    "properties": {
        "username": {"type": "string"},
        "display_name": {"type": "string"},
        "roles": {"type": "array", "items": _ROLE_ENUM},
        "disabled": {"type": "boolean"},
        "last_login_at": {"type": ["string", "null"], "format": "date-time"},
    },
}
_LOG_ITEM = {
    "type": "object",
    "required": ["masked_text", "stage", "created_at"],
    "properties": {
        "masked_text": {"type": "string"},
        "stage": {"enum": _STAGES},
        "group": {"type": ["string", "null"]},
        "degree": {"type": ["string", "null"]},
        "created_at": _DT,
    },
}
_FLAG_ITEM = {
    "type": "object",
    "required": ["flag_id", "level", "source", "masked_excerpt", "created_on"],
    "properties": {
        "flag_id": {"type": "string", "format": "uuid"},
        "level": {"enum": ["stress", "self_harm"]},
        "source": {"enum": ["word_list", "ai", "both"]},
        "masked_excerpt": {"type": "string", "maxLength": 200},
        "stage": {"enum": _STAGES},
        "outcome": {"enum": ["continued", "later", "start_fresh", "none"]},
        "reviewed": {"type": "boolean"},
        "created_on": {"type": "string", "format": "date"},
    },
}
_CONFIG = {
    "type": "object",
    "properties": {
        "release": {"enum": ["R1", "R2"]},
        "helpline_block_id": {"type": "string"},
        "security": {
            "type": "object",
            "properties": {
                "app_env": {"enum": ["prod", "dev", "test"]},
                "ai_enabled": {"type": "boolean"},
                "ai_global_hourly_call_limit": {"type": "integer"},
                "admin_allowed_cidrs": {"type": "array", "items": {"type": "string"}},
                "cookie_secure": {"type": "boolean"},
            },
        },
        "hard_limits": {
            "type": "object",
            "properties": {
                k: {"enum": [v]}
                for k, v in (
                    ("attempts_per_slot", 2),
                    ("max_questions", 12),
                    ("conversation_seconds", 360),
                    ("max_words_per_message", 25),
                    ("off_topic_streak", 2),
                    ("student_questions_in_chat", 3),
                    ("ai_call_cap", 20),
                    ("report_calls", 1),
                    ("resume_days", 7),
                )
            },
        },
    },
}
_METRICS = {
    "type": "object",
    "properties": {
        **{
            k: {"type": "integer"}
            for k in (
                "sessions_started distress_stops template_reports unmatched_ideas "
                "missing_degrees ai_calls_last_hour ai_tokens_last_hour"
            ).split()
        },
        **{
            k: {"type": "number"}
            for k in (
                "finish_rate time_taken_median_s time_taken_p80_s sounds_like_you_mean "
                "clarity_rise_mean clarity_rise_share ai_pass_rate "
                "sessions_without_fallback_share determinism_replay_ok_share"
            ).split()
        },
        "fallback_counts": {"type": "object"},
        "ai_breaker_open": {"type": "boolean"},
        "ai_enabled": {"type": "boolean"},
        "security_events": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["kind", "at"],
                "properties": {
                    "kind": {
                        "enum": ["resume_bruteforce_suspected", "ai_breaker_open", "admin_lockout"]
                    },
                    "at": _DT,
                    "count": {"type": "integer"},
                },
            },
        },
    },
}


# ---- request bodies --------------------------------------------------------------------------


class ReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=500)


class NewUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-z][a-z0-9_.-]{2,31}$")
    display_name: str = Field(min_length=1, max_length=64)
    roles: list[Literal["editor", "fact_checker", "safety_reviewer", "admin"]] = Field(min_length=1)


class UpdateUserBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roles: list[Literal["editor", "fact_checker", "safety_reviewer", "admin"]] | None = None
    disabled: bool | None = None
    current_password: str | None = Field(default=None, max_length=256)


class PasswordBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    setup_token: str | None = Field(default=None, max_length=256)
    current_password: str | None = Field(default=None, max_length=256)
    new_password: str = Field(max_length=256)


class ConfigBody(BaseModel):
    """The AppConfig object. `security` and `hard_limits` are read-only: accepted, ignored."""

    model_config = ConfigDict(extra="forbid")
    release: Literal["R1", "R2"] | None = None
    helpline_block_id: str | None = Field(default=None, max_length=64)
    security: dict[str, Any] | None = None
    hard_limits: dict[str, Any] | None = None


# ---- wiring ----------------------------------------------------------------------------------


def ops_admin(request: Request, engine: Annotated[AsyncEngine, Depends(admin_engine)]) -> OpsAdmin:
    state = request.app.state
    if getattr(state, "ops_admin", None) is None:
        state.ops_admin = OpsAdmin(engine, state.settings, getattr(state, "clock", utcnow))
    return state.ops_admin  # type: ignore[no-any-return]


Ops = Annotated[OpsAdmin, Depends(ops_admin)]
ADMIN = require("admin")


def paging(request: Request) -> tuple[str | None, int]:
    """`cursor` and `limit` read by hand: the contract lists no 422 for these two routes."""
    q = request.query_params
    cursor = q.get("cursor")
    if cursor is not None and len(cursor) > 200:
        raise invalid("cursor", "too_long")
    try:
        limit = int(q.get("limit", 50))
    except ValueError:
        raise invalid("limit", "int") from None
    if not 1 <= limit <= 100:
        raise invalid("limit", "range")
    return cursor, limit


# ---- review logs, flagged sessions -----------------------------------------------------------


@router.get(
    "/logs/{log}",
    tags=["admin-ops"],
    operation_id="listReviewLog",
    response_model=None,
    responses={
        **_ok(_page(_LOG_ITEM), "Page (JSON) or CSV export"),
        **_err(401, 403),
    },
)
async def list_review_log(
    request: Request,
    admin: Annotated[Admin, require("editor", "fact_checker", "admin")],
    svc: Ops,
) -> Any:
    log = request.path_params["log"]
    cursor, limit = paging(request)
    format = request.query_params.get("format", "json")  # noqa: A001 - the contract's name
    if format not in ("json", "csv"):
        raise invalid("format", "enum")
    page = await svc.review_log(log, cursor, limit)
    if format == "csv":
        return Response(
            to_csv(page.items),
            media_type="text/csv",
            headers={
                **_NO_STORE,
                "Content-Disposition": f'attachment; filename="{log}.csv"',
                "X-Next-Cursor": page.next_cursor or "",
            },
        )
    return {"items": page.items, "next_cursor": page.next_cursor}


@router.get(
    "/flagged-sessions",
    tags=["admin-ops"],
    operation_id="listFlaggedSessions",
    response_model=None,
    responses={**_ok(_page(_FLAG_ITEM), "Page"), **_err(401, 403)},
)
async def list_flagged_sessions(
    request: Request,
    admin: Annotated[Admin, require("safety_reviewer", "admin")],
    svc: Ops,
) -> dict[str, Any]:
    cursor, limit = paging(request)
    page = await svc.flagged(cursor, limit)
    return {"items": page.items, "next_cursor": page.next_cursor}


@router.post(
    "/flagged-sessions/{flag_id}/review",
    tags=["admin-ops"],
    operation_id="markFlagReviewed",
    status_code=204,
    responses=_err(401, 403),
)
async def mark_flag_reviewed(
    request: Request,
    admin: Annotated[Admin, require("safety_reviewer", "admin")],
    svc: Ops,
) -> Response:
    # Path and body are read by hand: the contract lists only 401/403/204 for this route.
    try:
        flag_id = UUID(request.path_params["flag_id"])
    except ValueError:
        raise ApiError(404, "NOT_FOUND") from None
    # The body is optional; when sent it must still be valid. The note is not stored: the flag
    # row has no free-text column by design (C10), so nothing can link it back to a student.
    if await request.body():
        await parse(request, ReviewBody)
    await svc.mark_reviewed(flag_id)
    return Response(status_code=204)


# ---- users, password -------------------------------------------------------------------------


@router.get(
    "/users",
    tags=["admin-ops"],
    operation_id="listAdminUsers",
    response_model=None,
    responses={
        **_ok({"type": "array", "items": _USER}, "Users (max 5)"),
        **_err(401, 403),
    },
)
async def list_admin_users(admin: Annotated[Admin, ADMIN], svc: Ops) -> list[dict[str, Any]]:
    return await svc.list_users()


@router.post(
    "/users",
    tags=["admin-ops"],
    operation_id="createAdminUser",
    status_code=201,
    response_model=None,
    responses={
        201: {
            "description": "Created; returns a one-time setup token (shown once)",
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["user", "setup_token", "setup_expires_at"],
                        "properties": {
                            "user": _USER,
                            "setup_token": {"type": "string"},
                            "setup_expires_at": _DT,
                        },
                    }
                }
            },
        },
        **_err(401, 403, 409),
    },
)
async def create_admin_user(
    request: Request, response: Response, admin: Annotated[Admin, ADMIN], svc: Ops
) -> dict[str, Any]:
    body = await parse(request, NewUserBody)
    user, token, expires = await svc.create_user(
        admin, body.username, body.display_name, sorted(set(body.roles))
    )
    response.headers.update(_NO_STORE)
    return {"user": user, "setup_token": token, "setup_expires_at": expires}


@router.put(
    "/users/{username}",
    tags=["admin-ops"],
    operation_id="updateAdminUser",
    response_model=None,
    responses={**_ok(_USER, "Updated"), **_err(401, 403)},
)
async def update_admin_user(
    request: Request, admin: Annotated[Admin, ADMIN], svc: Ops
) -> dict[str, Any]:
    username = request.path_params["username"]
    body = await parse(request, UpdateUserBody)
    return await svc.update_user(
        admin,
        username,
        roles=sorted(set(body.roles)) if body.roles is not None else None,
        disabled=body.disabled,
        current_password=body.current_password,
    )


@router.post(
    "/password",
    tags=["admin-auth"],
    operation_id="setAdminPassword",
    status_code=204,
    responses=_err(401, 422, 429),
)
async def set_admin_password(
    request: Request, svc: Ops, authsvc: Annotated[auth.AuthService, Depends(auth.auth_service)]
) -> Response:
    """With `setup_token`: no session (first password). Without: signed in, CSRF-checked."""
    body = await parse(request, PasswordBody)
    ip = auth.request_ip(request)
    if body.setup_token:
        if body.current_password:
            raise invalid("current_password", "unexpected")
        await svc.set_password_with_token(body.setup_token, body.new_password, ip)
    else:
        admin = await auth.current_admin(request, authsvc)
        if not body.current_password:
            raise invalid("current_password", "missing")
        await svc.change_password(admin, body.current_password, body.new_password, ip)
    return Response(status_code=204, headers=_NO_STORE)


# ---- config, metrics -------------------------------------------------------------------------


@router.get(
    "/config",
    tags=["admin-ops"],
    operation_id="getConfig",
    response_model=None,
    responses={**_ok(_CONFIG, "Effective non-secret config"), **_err(401, 403)},
)
async def get_config(admin: Annotated[Admin, ADMIN], svc: Ops) -> dict[str, Any]:
    return await svc.get_config()


@router.put(
    "/config",
    tags=["admin-ops"],
    operation_id="updateConfig",
    response_model=None,
    responses={**_ok(_CONFIG, "Updated"), **_err(401, 403)},
)
async def update_config(
    request: Request, admin: Annotated[Admin, ADMIN], svc: Ops
) -> dict[str, Any]:
    body = await parse(request, ConfigBody)
    return await svc.update_config(
        admin, release=body.release, helpline_block_id=body.helpline_block_id
    )


@router.get(
    "/metrics",
    tags=["admin-ops"],
    operation_id="getMetrics",
    response_model=None,
    responses={**_ok(_METRICS, "Aggregates only"), **_err(401, 403)},
)
async def get_metrics(
    request: Request,
    admin: Annotated[Admin, require("editor", "fact_checker", "safety_reviewer", "admin")],
    svc: Ops,
) -> dict[str, Any]:
    # Query read by hand (the contract lists no 422 here); bad values are still a 422.
    q = request.query_params
    try:
        start = date.fromisoformat(q["from"]) if "from" in q else None
        end = date.fromisoformat(q["to"]) if "to" in q else None
    except ValueError:
        raise invalid("from" if "from" in q else "to", "date") from None
    if q.get("release", "R1") not in ("R1", "R2"):
        raise invalid("release", "enum")
    return await svc.metrics(start, end)


__all__ = ["router"]
