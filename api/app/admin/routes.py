"""Admin routes: login/logout/me and the KB admin API (api/openapi.yaml, admin-auth + admin-kb).

Every path is under /api/admin, so the request-safety middleware has already enforced the admin
network (C7), the Origin check (C8) and the 2 MB body limit (C5) before a handler runs. Handlers
add the cookie session, the CSRF double-submit and the role check (`require`).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.admin import auth, security
from app.admin.auth import Admin, AuthService, auth_service, require
from app.admin.kb import RELEASES, STATUSES, KbAdmin
from app.admin.ops import OpsAdmin
from app.admin.views import (
    Approved,
    AuditPage,
    FlaggedPage,
    ImportReport,
    KbPage,
    KbRow,
    KbVersions,
    Metrics,
    ReviewLogPage,
)
from app.db.admin import admin_engine
from app.safety.errors import ApiError
from app.session.clock import utcnow
from app.session.views import ErrorEnvelope

router = APIRouter(prefix="/api/admin")


def _err(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {c: {"model": ErrorEnvelope, "description": "Error"} for c in codes}


# AdminMe is `allOf: [AdminUser, {csrf_token}]` in the contract; served the same way.
_ME_SCHEMA = {
    "allOf": [
        {
            "type": "object",
            "required": ["username", "display_name", "roles", "disabled", "csrf_token"],
            "properties": {
                "username": {"type": "string"},
                "display_name": {"type": "string"},
                "roles": {"type": "array", "items": {"type": "string", "enum": list(auth.ROLES)}},
                "disabled": {"type": "boolean"},
                "last_login_at": {"type": ["string", "null"], "format": "date-time"},
                "csrf_token": {"type": "string"},
            },
        }
    ]
}
_ME_OK: dict[int | str, dict[str, Any]] = {
    200: {"description": "Admin user", "content": {"application/json": {"schema": _ME_SCHEMA}}}
}


_NO_STORE = {"Cache-Control": "no-store"}
EDIT_ROLES = ("editor", "fact_checker", "admin")
ALL_ROLES = ("editor", "fact_checker", "safety_reviewer", "admin")


async def parse[M: BaseModel](request: Request, model: type[M]) -> M:
    """Parse the JSON body ourselves so a bad one is a non-echoing 422 in the contract's shape."""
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


class LoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=64)
    password: str = Field(min_length=1, max_length=256)


class DraftBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    release: Literal["R1", "R2"] | None = None
    data: dict[str, Any]
    source_name: str | None = Field(default=None, max_length=300)
    source_url: str | None = Field(default=None, pattern=r"^https?://\S+$", max_length=2000)
    ai_drafted: bool | None = None
    base_version: int | None = Field(default=None, ge=1)


class ApprovalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_url_opened: Literal[True]
    checked_on: date
    note: str | None = Field(default=None, max_length=500)
    cleared_warnings: list[Literal["INSTRUCTION_LIKE_TEXT", "OFF_SOURCE_URL"]] = []


class RejectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=3, max_length=500)


def kb_admin(request: Request, engine: Annotated[AsyncEngine, Depends(admin_engine)]) -> KbAdmin:
    state = request.app.state
    if getattr(state, "kb_admin", None) is None:
        state.kb_admin = KbAdmin(
            engine, state.settings.app_release, getattr(state, "clock", utcnow)
        )
    return state.kb_admin  # type: ignore[no-any-return]


def ops_admin(request: Request, engine: Annotated[AsyncEngine, Depends(admin_engine)]) -> OpsAdmin:
    state = request.app.state
    if getattr(state, "ops_admin", None) is None:
        state.ops_admin = OpsAdmin(engine, getattr(state, "clock", utcnow))
    return state.ops_admin  # type: ignore[no-any-return]


Svc = Annotated[KbAdmin, Depends(kb_admin)]
Ops = Annotated[OpsAdmin, Depends(ops_admin)]
Auth = Annotated[AuthService, Depends(auth_service)]


def _me(admin: Admin, last_login: Any, csrf: str) -> dict[str, Any]:
    return {
        "username": admin.username,
        "display_name": admin.username,
        "roles": list(admin.roles),
        "disabled": False,
        "last_login_at": last_login,
        "csrf_token": csrf,
    }


# ---- auth ----------------------------------------------------------------------------------


@router.post(
    "/login",
    tags=["admin-auth"],
    operation_id="adminLogin",
    response_model=None,
    responses={**_ME_OK, **_err(401, 422, 429)},
)
async def login(request: Request, response: Response, svc: Auth) -> dict[str, Any]:
    body = await parse(request, LoginBody)
    admin, cookie, csrf = await svc.login(body.username, body.password, auth.request_ip(request))
    auth.set_cookies(request, response, cookie, csrf)
    response.headers.update(_NO_STORE)
    return _me(admin, await svc.last_login(admin), csrf)


@router.post(
    "/logout",
    tags=["admin-auth"],
    operation_id="adminLogout",
    status_code=204,
    responses=_err(401, 403),
)
async def logout(
    admin: Annotated[Admin, require("editor", "fact_checker", "safety_reviewer", "admin")],
    svc: Auth,
) -> Response:
    await svc.logout(admin)
    out = Response(status_code=204)
    auth.clear_cookies(out)
    return out


@router.get(
    "/me",
    tags=["admin-auth"],
    operation_id="adminMe",
    response_model=None,
    responses={**_ME_OK, **_err(401)},
)
async def me(
    request: Request,
    response: Response,
    admin: Annotated[Admin, require("editor", "fact_checker", "safety_reviewer", "admin")],
    svc: Auth,
) -> dict[str, Any]:
    csrf = request.cookies.get(auth.CSRF_COOKIE)
    if not csrf or security.sha256(csrf) != request.state.csrf_hash:
        csrf = await svc.new_csrf(admin)
        cookie = request.cookies.get(auth.COOKIE) or ""
        auth.set_cookies(request, response, cookie, csrf)
    response.headers.update(_NO_STORE)
    return _me(admin, await svc.last_login(admin), csrf)


# ---- KB ------------------------------------------------------------------------------------
# /kb/import first: POST /kb/{table} would otherwise take "import" as a table name.


@router.post(
    "/kb/import",
    tags=["admin-kb"],
    operation_id="importKbSheet",
    response_model=ImportReport,
    response_model_exclude_none=True,
    responses=_err(401, 403, 404, 413, 422),
)
async def import_kb_sheet(
    request: Request,
    admin: Annotated[Admin, require(*EDIT_ROLES)],
    svc: Svc,
    file: Annotated[UploadFile, File()],
    table: Annotated[str, Form()],
    release: Annotated[str | None, Form()] = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    limit = request.app.state.settings.max_import_bytes
    raw = await file.read(limit + 1)
    return await svc.import_csv(
        table, raw, admin, release=release, dry_run=dry_run, max_bytes=limit
    )


@router.get(
    "/kb/{table}",
    tags=["admin-kb"],
    operation_id="listKbRows",
    response_model=KbPage,
    response_model_exclude_none=False,
    responses=_err(401, 403, 404, 422),
)
async def list_kb_rows(
    table: str,
    admin: Annotated[Admin, require(*EDIT_ROLES)],
    svc: Svc,
    status: Annotated[str | None, Query()] = None,
    release: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    if status is not None and status not in STATUSES:
        raise ApiError(422, "VALIDATION_ERROR", {"fields": [{"path": "status", "type": "enum"}]})
    if release is not None and release not in RELEASES:
        raise ApiError(422, "VALIDATION_ERROR", {"fields": [{"path": "release", "type": "enum"}]})
    page = await svc.list_rows(
        table, status=status, release=release, q=q, cursor=cursor, limit=limit
    )
    return {"items": page.items, "next_cursor": page.next_cursor}


@router.post(
    "/kb/{table}",
    tags=["admin-kb"],
    operation_id="createKbDraft",
    status_code=201,
    response_model=KbRow,
    responses=_err(401, 403, 404, 409, 422),
)
async def create_kb_draft(
    table: str, request: Request, admin: Annotated[Admin, require(*EDIT_ROLES)], svc: Svc
) -> dict[str, Any]:
    body = await parse(request, DraftBody)
    return await svc.save(table, None, admin, **body.model_dump())


@router.get(
    "/kb/{table}/{id}",
    tags=["admin-kb"],
    operation_id="getKbRow",
    response_model=KbVersions,
    responses=_err(401, 403, 404, 422),
)
async def get_kb_row(
    table: str, id: str, admin: Annotated[Admin, require(*EDIT_ROLES)], svc: Svc
) -> dict[str, Any]:
    return {"id": id, "versions": await svc.versions(table, id)}


@router.put(
    "/kb/{table}/{id}",
    tags=["admin-kb"],
    operation_id="editKbRow",
    status_code=201,
    response_model=KbRow,
    responses=_err(401, 403, 404, 409, 422),
)
async def edit_kb_row(
    table: str,
    id: str,
    request: Request,
    admin: Annotated[Admin, require(*EDIT_ROLES)],
    svc: Svc,
) -> dict[str, Any]:
    body = await parse(request, DraftBody)
    return await svc.save(table, id, admin, **body.model_dump())


@router.post(
    "/kb/{table}/{id}/versions/{version}/approve",
    tags=["admin-kb"],
    operation_id="approveKbRow",
    response_model=Approved,
    responses=_err(401, 403, 404, 409, 422),
)
async def approve_kb_row(
    table: str,
    id: str,
    version: int,
    request: Request,
    admin: Annotated[Admin, require("fact_checker")],
    svc: Svc,
) -> dict[str, Any]:
    body = await parse(request, ApprovalBody)
    row, kb_version = await svc.approve(
        table,
        id,
        version,
        admin,
        checked_on=body.checked_on,
        note=body.note,
        cleared=list(body.cleared_warnings),
    )
    return {"row": row, "kb_version": kb_version}


@router.post(
    "/kb/{table}/{id}/versions/{version}/reject",
    tags=["admin-kb"],
    operation_id="rejectKbRow",
    response_model=KbRow,
    responses=_err(401, 403, 404, 409, 422),
)
async def reject_kb_row(
    table: str,
    id: str,
    version: int,
    request: Request,
    admin: Annotated[Admin, require("fact_checker")],
    svc: Svc,
) -> dict[str, Any]:
    body = await parse(request, RejectBody)
    return await svc.reject(table, id, version, admin, body.reason)


@router.get(
    "/audit-log",
    tags=["admin-ops"],
    operation_id="listAuditLog",
    response_model=AuditPage,
    responses=_err(401, 403, 422),
)
async def list_audit_log(
    admin: Annotated[Admin, require("fact_checker", "admin")],
    svc: Svc,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    page = await svc.audit_page(cursor, limit)
    return {"items": page.items, "next_cursor": page.next_cursor}


# ---- ops: logs, flagged sessions, metrics (FR-52, FR-57, GD-4) --------------------------------

_CSV_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


@router.get(
    "/logs/{log}",
    tags=["admin-ops"],
    operation_id="listReviewLog",
    response_model=None,
    responses={
        200: {
            "model": ReviewLogPage,
            "description": "Page (JSON) or CSV export",
            "content": {"text/csv": {"schema": {"type": "string"}}},
        },
        **_err(401, 403, 404, 422),
    },
)
async def list_review_log(
    log: str,
    admin: Annotated[Admin, require(*EDIT_ROLES)],
    ops: Ops,
    format: Annotated[str, Query(max_length=8)] = "json",
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Response:
    if format not in ("json", "csv"):
        raise ApiError(422, "VALIDATION_ERROR", {"fields": [{"path": "format", "type": "enum"}]})
    out = await ops.review_log(
        log, fmt="csv" if format == "csv" else "json", cursor=cursor, limit=limit
    )
    if isinstance(out, str):
        return Response(
            out,
            media_type="text/csv; charset=utf-8",
            headers={**_CSV_HEADERS, "Content-Disposition": f'attachment; filename="{log}.csv"'},
        )
    return JSONResponse(
        ReviewLogPage.model_validate(out).model_dump(mode="json", exclude_none=False)
    )


@router.get(
    "/flagged-sessions",
    tags=["admin-ops"],
    operation_id="listFlaggedSessions",
    response_model=FlaggedPage,
    response_model_exclude_none=True,
    responses=_err(401, 403, 422),
)
async def list_flagged_sessions(
    admin: Annotated[Admin, require("safety_reviewer", "admin")],
    ops: Ops,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict[str, Any]:
    return await ops.flagged(cursor=cursor, limit=limit)


@router.get(
    "/metrics",
    tags=["admin-ops"],
    operation_id="getMetrics",
    response_model=Metrics,
    response_model_exclude_none=True,
    responses=_err(401, 403, 422),
)
async def get_metrics(
    request: Request,
    admin: Annotated[Admin, require(*ALL_ROLES)],
    ops: Ops,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: Annotated[date | None, Query()] = None,
    release: Annotated[Literal["R1", "R2"] | None, Query()] = None,
) -> dict[str, Any]:
    return await ops.metrics(frm=from_, to=to, ai_enabled=request.app.state.settings.ai_enabled)
