"""Admin team service: flag review, users, passwords, config (YAA-180).

The review logs, the flagged-sessions list and the metrics are YAA-85 (PR #76).

All through the admin pool (`app_admin`). Nothing here reads or returns a session id, a resume
code, an IP, a password, a token or a hash. Every change writes its audit row in the same
transaction as the change (ADR-0008).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from opentelemetry import trace
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.admin import security
from app.admin.auth import Admin, audit
from app.config import Settings
from app.ratelimit.limiter import RateLimiter
from app.ratelimit.store import PgRateLimitStore
from app.safety.errors import ApiError
from app.session.clock import Clock, utcnow

tracer = trace.get_tracer("app.admin.team")

SETUP_TOKEN_TTL = timedelta(hours=48)
HARD_LIMITS: dict[str, int] = {
    "attempts_per_slot": 2,
    "max_questions": 12,
    "conversation_seconds": 360,
    "max_words_per_message": 25,
    "off_topic_streak": 2,
    "student_questions_in_chat": 3,
    "ai_call_cap": 20,
    "report_calls": 1,
    "resume_days": 7,
}


def _fields(path: str, kind: str) -> dict[str, Any]:
    return {"fields": [{"path": path, "type": kind}]}


def invalid(path: str, kind: str = "invalid") -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", _fields(path, kind))


def _user_view(r: Any) -> dict[str, Any]:
    return {
        "username": r["username"],
        "display_name": r["display_name"] or r["username"],
        "roles": list(r["roles"]),
        "disabled": not r["active"],
        "last_login_at": r["last_login_at"],
    }


_USER_COLS = "id, username, display_name, roles, active, last_login_at"


def _db_conflict(exc: DBAPIError) -> ApiError | None:
    """The user-table refusals that are 409s in the contract (duplicate name, the 5-user cap)."""
    orig = exc.orig
    state = getattr(orig, "sqlstate", None) or ""
    diag = getattr(orig, "diag", None)
    message = (getattr(diag, "message_primary", None) or "") if diag else ""
    if state == "23505" or message.startswith("at most 5 active admin users"):
        return ApiError(409, "STATE_CONFLICT")
    return None


class TeamAdmin:
    def __init__(self, engine: AsyncEngine, settings: Settings, clock: Clock = utcnow) -> None:
        self.engine = engine
        self.settings = settings
        self.clock = clock
        self.limiter = RateLimiter(PgRateLimitStore(engine), settings, clock)

    # ---- flagged sessions: review (the list is YAA-85) --------------------------------

    async def mark_reviewed(self, flag_id: UUID) -> None:
        with tracer.start_as_current_span("admin.flag_review"):
            async with self.engine.begin() as conn:
                found = (
                    await conn.execute(
                        text(
                            "UPDATE distress_flag SET reviewed = true, "
                            "reviewed_on = COALESCE(reviewed_on, current_date) "
                            "WHERE flag_id = :f RETURNING 1"
                        ),
                        {"f": flag_id},
                    )
                ).first()
            if found is None:
                raise ApiError(404, "NOT_FOUND")

    # ---- users -------------------------------------------------------------------------

    async def list_users(self) -> list[dict[str, Any]]:
        async with self.engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text(f"SELECT {_USER_COLS} FROM admin_user ORDER BY username")  # noqa: S608
                    )
                )
                .mappings()
                .all()
            )
        return [_user_view(r) for r in rows]

    async def create_user(
        self, actor: Admin, username: str, display_name: str, roles: list[str]
    ) -> tuple[dict[str, Any], str, datetime]:
        """New account with a password nobody knows plus a one-time setup token (shown once)."""
        with tracer.start_as_current_span("admin.user_create"):
            now = self.clock()
            token = security.new_token()
            expires = now + SETUP_TOKEN_TTL
            placeholder = security.hash_password(security.new_token())
            try:
                async with self.engine.begin() as conn:
                    row = (
                        (
                            await conn.execute(
                                text(
                                    "INSERT INTO admin_user (username, display_name, "
                                    "password_hash, roles) VALUES (:u, :d, :h, :r) "
                                    f"RETURNING {_USER_COLS}"  # noqa: S608
                                ),
                                {"u": username, "d": display_name, "h": placeholder, "r": roles},
                            )
                        )
                        .mappings()
                        .one()
                    )
                    await conn.execute(
                        text(
                            "INSERT INTO admin_setup_token (admin_user_id, token_hash, "
                            "created_at, expires_at) VALUES (:i, :t, :n, :e)"
                        ),
                        {"i": row["id"], "t": security.sha256(token), "n": now, "e": expires},
                    )
                    await audit(
                        conn,
                        actor_id=actor.id,
                        actor=actor.username,
                        action="user_create",
                        table="admin_user",
                        row_id=username,
                        detail={"roles": sorted(roles)},
                    )
            except DBAPIError as exc:
                raise _db_conflict(exc) or exc from None
            return _user_view(row), token, expires

    async def update_user(
        self,
        actor: Admin,
        username: str,
        *,
        roles: list[str] | None,
        disabled: bool | None,
        current_password: str | None,
    ) -> dict[str, Any]:
        with tracer.start_as_current_span("admin.user_update"):
            if roles is not None and not roles:
                raise invalid("roles", "too_short")
            if roles is not None:
                await self._confirm_password(actor, current_password)
            try:
                async with self.engine.begin() as conn:
                    # One writer at a time on the user list, so the last-admin check is sound.
                    await conn.execute(
                        text("SELECT pg_advisory_xact_lock(hashtext('admin_users'))")
                    )
                    row = (
                        (
                            await conn.execute(
                                text(
                                    f"SELECT {_USER_COLS} FROM admin_user "  # noqa: S608
                                    "WHERE lower(username) = :u"
                                ),
                                {"u": username.lower()},
                            )
                        )
                        .mappings()
                        .first()
                    )
                    if row is None:
                        raise ApiError(404, "NOT_FOUND")
                    new_roles = sorted(roles) if roles is not None else list(row["roles"])
                    new_active = (not disabled) if disabled is not None else row["active"]
                    if row["id"] == actor.id and not new_active:
                        raise invalid("disabled", "self")
                    updated = (
                        (
                            await conn.execute(
                                text(
                                    "UPDATE admin_user SET roles = :r, active = :a WHERE id = :i "
                                    f"RETURNING {_USER_COLS}"  # noqa: S608
                                ),
                                {"r": new_roles, "a": new_active, "i": row["id"]},
                            )
                        )
                        .mappings()
                        .one()
                    )
                    admins = (
                        await conn.execute(
                            text(
                                "SELECT count(*) FROM admin_user "
                                "WHERE active AND 'admin' = ANY(roles)"
                            )
                        )
                    ).scalar_one()
                    if admins < 1:
                        raise ApiError(409, "STATE_CONFLICT")
                    if not new_active:
                        await conn.execute(
                            text(
                                "UPDATE admin_session SET revoked_at = :n "
                                "WHERE admin_user_id = :i AND revoked_at IS NULL"
                            ),
                            {"n": self.clock(), "i": row["id"]},
                        )
                    await audit(
                        conn,
                        actor_id=actor.id,
                        actor=actor.username,
                        action="user_update",
                        table="admin_user",
                        row_id=row["username"],
                        detail={
                            "roles_from": sorted(row["roles"]),
                            "roles_to": new_roles,
                            "disabled": not new_active,
                        },
                    )
            except DBAPIError as exc:
                raise _db_conflict(exc) or exc from None
            return _user_view(updated)

    async def _confirm_password(self, actor: Admin, password: str | None) -> None:
        """The acting admin's own password, else 422 (no value in the error)."""
        if not password:
            raise invalid("current_password", "missing")
        async with self.engine.connect() as conn:
            stored = (
                await conn.execute(
                    text("SELECT password_hash FROM admin_user WHERE id = :i"), {"i": actor.id}
                )
            ).scalar_one_or_none()
        if stored is None or not security.verify_password(stored, password):
            raise invalid("current_password", "wrong")

    # ---- password ----------------------------------------------------------------------

    async def set_password_with_token(self, token: str, new_password: str, ip: str) -> None:
        """Trade a one-time setup token for a first password. Throttled like login."""
        with tracer.start_as_current_span("admin.password_setup"):
            attempt = await self.limiter.admin_login_attempt("setup-token", ip)
            if not attempt.allowed:
                raise ApiError(
                    429, "RATE_LIMITED", headers={"Retry-After": str(attempt.retry_after)}
                )
            problem = security.password_problem(new_password)
            now = self.clock()
            async with self.engine.begin() as conn:
                row = (
                    (
                        await conn.execute(
                            text(
                                "SELECT t.admin_user_id, u.username, u.active FROM "
                                "admin_setup_token t JOIN admin_user u ON u.id = t.admin_user_id "
                                "WHERE t.token_hash = :h AND t.expires_at > :n FOR UPDATE OF t"
                            ),
                            {"h": security.sha256(token), "n": now},
                        )
                    )
                    .mappings()
                    .first()
                )
                if row is None or not row["active"]:
                    ok = False
                elif problem:
                    raise invalid("new_password", "policy")
                else:
                    ok = True
                    await conn.execute(
                        text(
                            "UPDATE admin_user SET password_hash = :h, password_changed_at = :n "
                            "WHERE id = :i"
                        ),
                        {
                            "h": security.hash_password(new_password),
                            "n": now,
                            "i": row["admin_user_id"],
                        },
                    )
                    await conn.execute(
                        text("DELETE FROM admin_setup_token WHERE admin_user_id = :i"),
                        {"i": row["admin_user_id"]},
                    )
                    await audit(
                        conn,
                        actor_id=row["admin_user_id"],
                        actor=row["username"],
                        action="user_update",
                        table="admin_user",
                        row_id=row["username"],
                        detail={"change": "password_setup"},
                    )
            if not ok:
                await self.limiter.admin_login_failed("setup-token", ip, attempt)
                raise ApiError(401, "UNAUTHENTICATED")
            await self.limiter.admin_login_ok("setup-token", ip)

    async def change_password(
        self, admin: Admin, current_password: str, new_password: str, ip: str
    ) -> None:
        """Logged-in change. Wrong current password counts toward the login lockout."""
        with tracer.start_as_current_span("admin.password_change"):
            attempt = await self.limiter.admin_login_attempt(admin.username, ip)
            if not attempt.allowed:
                raise ApiError(
                    429, "RATE_LIMITED", headers={"Retry-After": str(attempt.retry_after)}
                )
            async with self.engine.connect() as conn:
                stored = (
                    await conn.execute(
                        text("SELECT password_hash FROM admin_user WHERE id = :i"),
                        {"i": admin.id},
                    )
                ).scalar_one_or_none()
            if stored is None or not security.verify_password(stored, current_password):
                await self.limiter.admin_login_failed(admin.username, ip, attempt)
                raise invalid("current_password", "wrong")
            await self.limiter.admin_login_ok(admin.username, ip)
            if security.password_problem(new_password):
                raise invalid("new_password", "policy")
            now = self.clock()
            async with self.engine.begin() as conn:
                await conn.execute(
                    text(
                        "UPDATE admin_user SET password_hash = :h, password_changed_at = :n "
                        "WHERE id = :i"
                    ),
                    {"h": security.hash_password(new_password), "n": now, "i": admin.id},
                )
                # Every other session of this account ends; this one stays.
                await conn.execute(
                    text(
                        "UPDATE admin_session SET revoked_at = :n "
                        "WHERE admin_user_id = :i AND id <> :s AND revoked_at IS NULL"
                    ),
                    {"n": now, "i": admin.id, "s": admin.session_id},
                )
                await audit(
                    conn,
                    actor_id=admin.id,
                    actor=admin.username,
                    action="user_update",
                    table="admin_user",
                    row_id=admin.username,
                    detail={"change": "password"},
                )

    # ---- config ------------------------------------------------------------------------

    async def get_config(self) -> dict[str, Any]:
        s = self.settings
        async with self.engine.connect() as conn:
            helpline = (
                await conn.execute(text("SELECT helpline_block_id FROM app_config"))
            ).scalar_one_or_none()
        cfg: dict[str, Any] = {
            "release": s.app_release,
            "security": {
                "app_env": s.app_env,
                "ai_enabled": s.ai_enabled,
                "ai_global_hourly_call_limit": s.ai_global_hourly_call_limit,
                "admin_allowed_cidrs": [c.strip() for c in s.admin_allowed_cidrs.split(",") if c],
                "cookie_secure": s.cookie_secure,
            },
            "hard_limits": dict(HARD_LIMITS),
        }
        if helpline:
            cfg["helpline_block_id"] = helpline
        return cfg

    async def update_config(
        self, actor: Admin, *, release: str | None, helpline_block_id: str | None
    ) -> dict[str, Any]:
        """Only the helpline block is settable. `release` comes from APP_RELEASE (env)."""
        with tracer.start_as_current_span("admin.config_update"):
            if release is not None and release != self.settings.app_release:
                raise invalid("release", "read_only")
            if helpline_block_id is not None:
                async with self.engine.begin() as conn:
                    await self._set_helpline(conn, actor, helpline_block_id)
        return await self.get_config()

    async def _set_helpline(self, conn: AsyncConnection, actor: Admin, block_id: str) -> None:
        ok = (
            await conn.execute(
                text(
                    "SELECT 1 FROM distress_screen_text WHERE id = :i "
                    "AND status = 'approved' AND part = 'helpline_block' LIMIT 1"
                ),
                {"i": block_id},
            )
        ).first()
        if ok is None:
            raise invalid("helpline_block_id", "not_approved")
        old = (
            await conn.execute(text("SELECT helpline_block_id FROM app_config FOR UPDATE"))
        ).scalar_one_or_none()
        await conn.execute(
            text("UPDATE app_config SET helpline_block_id = :b, updated_at = :n, updated_by = :a"),
            {"b": block_id, "n": self.clock(), "a": actor.id},
        )
        await audit(
            conn,
            actor_id=actor.id,
            actor=actor.username,
            action="config_update",
            table="app_config",
            row_id="helpline_block_id",
            detail={"from": old, "to": block_id},
        )


__all__ = ["TeamAdmin", "invalid"]
