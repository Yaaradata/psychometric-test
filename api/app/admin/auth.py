"""Admin login, server-side sessions and the request guards (cookie session + CSRF, ADR-0010).

Tables: `admin_user`, `admin_session` (30-min idle, 12-h absolute), `rate_limit` (bucket
`admin_login`, 5 failures per account+IP per 15 minutes) and `audit_log` (failures). All through
the admin pool. Nothing here ever logs or returns a password, token or hash.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Request, Response
from opentelemetry import trace
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.admin import security
from app.config import Settings
from app.db.admin import admin_engine
from app.safety.errors import ApiError
from app.safety.http import TrustedProxies, client_ip
from app.session.clock import Clock, utcnow

tracer = trace.get_tracer("app.admin.auth")

COOKIE = "cg_admin"
CSRF_COOKIE = "cg_csrf"
COOKIE_PATH = "/api/admin"
IDLE = timedelta(minutes=30)
ABSOLUTE = timedelta(hours=12)
LOGIN_LIMIT = 5
LOGIN_WINDOW = timedelta(minutes=15)
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
ROLES = ("editor", "fact_checker", "safety_reviewer", "admin")


@dataclass(frozen=True)
class Admin:
    """The signed-in admin for this request."""

    id: UUID
    username: str
    roles: tuple[str, ...]
    session_id: UUID

    def has(self, *roles: str) -> bool:
        return any(r in self.roles for r in roles)


def window_start(now: datetime) -> datetime:
    step = int(LOGIN_WINDOW.total_seconds())
    return datetime.fromtimestamp(int(now.timestamp()) // step * step, tz=now.tzinfo)


async def audit(
    conn: Any,
    *,
    actor_id: UUID | None,
    actor: str,
    action: str,
    table: str | None = None,
    row_id: str | None = None,
    version: int | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    """One append-only audit row, in the caller's transaction (ADR-0008)."""
    await conn.execute(
        text(
            "INSERT INTO audit_log (actor_admin_id, actor, action, target_table, target_id, "
            "target_version, detail) VALUES (:a, :n, :act, :t, :i, :v, CAST(:d AS jsonb))"
        ),
        {
            "a": actor_id,
            "n": actor[:64],
            "act": action,
            "t": table,
            "i": row_id,
            "v": version,
            "d": json.dumps(detail or {}),
        },
    )


class AuthService:
    def __init__(self, engine: AsyncEngine, settings: Settings, clock: Clock = utcnow) -> None:
        self.engine = engine
        self.settings = settings
        self.clock = clock
        self._secret = settings.admin_session_secret.get_secret_value()
        self._rl_key = settings.rate_limit_key.get_secret_value()

    # ---- login -------------------------------------------------------------------------

    async def login(self, username: str, password: str, ip: str) -> tuple[Admin, str, str]:
        """Returns (admin, session cookie value, csrf token). Raises ApiError 401 / 429."""
        with tracer.start_as_current_span("admin.login"):
            now = self.clock()
            name = username.strip().lower()
            key = security.limiter_key(self._rl_key, name, ip)
            window = window_start(now)
            async with self.engine.begin() as conn:
                count = (
                    await conn.execute(
                        text(
                            "INSERT INTO rate_limit (bucket, key_hash, window_start, count) "
                            "VALUES ('admin_login', :k, :w, 1) "
                            "ON CONFLICT (bucket, key_hash, window_start) DO UPDATE "
                            "SET count = rate_limit.count + 1 WHERE rate_limit.count < :lim "
                            "RETURNING count"
                        ),
                        {"k": key, "w": window, "lim": LOGIN_LIMIT},
                    )
                ).scalar_one_or_none()
            if count is None:
                retry = max(1, int((window + LOGIN_WINDOW - now).total_seconds()))
                raise ApiError(429, "RATE_LIMITED", headers={"Retry-After": str(retry)})

            user = await self._user(name)
            ok = False
            if user is not None and user["active"]:
                ok = security.verify_password(user["password_hash"], password)
            else:
                security.verify_dummy(password)
            if not ok:
                async with self.engine.begin() as conn:
                    await audit(
                        conn,
                        actor_id=user["id"] if user else None,
                        actor=user["username"] if user else "unknown",
                        action="login_failed_lockout" if count >= LOGIN_LIMIT else "login_failed",
                    )
                raise ApiError(401, "UNAUTHENTICATED")
            assert user is not None
            token, csrf = security.new_token(), security.new_token()
            async with self.engine.begin() as conn:
                await conn.execute(
                    text("DELETE FROM rate_limit WHERE bucket = 'admin_login' AND key_hash = :k"),
                    {"k": key},
                )
                if security.needs_rehash(user["password_hash"]):
                    await conn.execute(
                        text("UPDATE admin_user SET password_hash = :h WHERE id = :i"),
                        {"h": security.hash_password(password), "i": user["id"]},
                    )
                await conn.execute(
                    text("UPDATE admin_user SET last_login_at = :n WHERE id = :i"),
                    {"n": now, "i": user["id"]},
                )
                sid = (
                    await conn.execute(
                        text(
                            "INSERT INTO admin_session (admin_user_id, token_hash, "
                            "csrf_token_hash, created_at, last_seen_at, expires_at) "
                            "VALUES (:u, :t, :c, :n, :n, :e) RETURNING id"
                        ),
                        {
                            "u": user["id"],
                            "t": security.sha256(token),
                            "c": security.sha256(csrf),
                            "n": now,
                            "e": now + ABSOLUTE,
                        },
                    )
                ).scalar_one()
            admin = Admin(user["id"], user["username"], tuple(user["roles"]), sid)
            return admin, security.sign(self._secret, token), csrf

    async def _user(self, username: str) -> dict[str, Any] | None:
        async with self.engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        text(
                            "SELECT id, username, password_hash, roles, active FROM admin_user "
                            "WHERE lower(username) = :u"
                        ),
                        {"u": username},
                    )
                )
                .mappings()
                .first()
            )
        return dict(row) if row else None

    # ---- session -----------------------------------------------------------------------

    async def authenticate(self, cookie: str | None) -> tuple[Admin, bytes] | None:
        """The admin behind a session cookie (and the stored CSRF hash), or None. Slides idle."""
        if not cookie:
            return None
        token = security.unsign(self._secret, cookie)
        if token is None:
            return None
        now = self.clock()
        async with self.engine.begin() as conn:
            row = (
                (
                    await conn.execute(
                        text(
                            "UPDATE admin_session s SET last_seen_at = :n "
                            "FROM admin_user u WHERE u.id = s.admin_user_id AND s.token_hash = :t "
                            "AND s.revoked_at IS NULL AND s.expires_at > :n "
                            "AND s.last_seen_at > :idle AND u.active "
                            "RETURNING u.id AS uid, u.username, u.roles, s.id AS sid, "
                            "s.csrf_token_hash"
                        ),
                        {"n": now, "t": security.sha256(token), "idle": now - IDLE},
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            return None
        admin = Admin(row["uid"], row["username"], tuple(row["roles"]), row["sid"])
        return admin, bytes(row["csrf_token_hash"])

    async def logout(self, admin: Admin) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(
                text("UPDATE admin_session SET revoked_at = :n WHERE id = :i"),
                {"n": self.clock(), "i": admin.session_id},
            )

    async def last_login(self, admin: Admin) -> datetime | None:
        async with self.engine.connect() as conn:
            return (
                await conn.execute(
                    text("SELECT last_login_at FROM admin_user WHERE id = :i"), {"i": admin.id}
                )
            ).scalar_one_or_none()

    async def new_csrf(self, admin: Admin) -> str:
        csrf = security.new_token()
        async with self.engine.begin() as conn:
            await conn.execute(
                text("UPDATE admin_session SET csrf_token_hash = :c WHERE id = :i"),
                {"c": security.sha256(csrf), "i": admin.session_id},
            )
        return csrf


# ---- FastAPI wiring --------------------------------------------------------------------


def auth_service(
    request: Request, engine: Annotated[AsyncEngine, Depends(admin_engine)]
) -> AuthService:
    state = request.app.state
    if getattr(state, "admin_auth", None) is None:
        state.admin_auth = AuthService(engine, state.settings, getattr(state, "clock", utcnow))
    return state.admin_auth  # type: ignore[no-any-return]


def request_ip(request: Request) -> str:
    """The client IP by the same rule as the middleware (C8)."""
    state = request.app.state
    if getattr(state, "admin_trusted", None) is None:
        s: Settings = state.settings
        state.admin_trusted = TrustedProxies(s.trusted_proxy_networks(), s.trusted_proxy_hosts())
    ip = client_ip(request.scope, state.admin_trusted.networks())
    return str(ip) if ip else "unknown"


def set_cookies(request: Request, response: Response, session_cookie: str, csrf: str) -> None:
    secure = request.app.state.settings.cookie_secure
    max_age = int(ABSOLUTE.total_seconds())
    response.set_cookie(
        COOKIE, session_cookie, max_age=max_age, path=COOKIE_PATH, httponly=True,
        secure=secure, samesite="strict",
    )  # fmt: skip
    response.set_cookie(
        CSRF_COOKIE, csrf, max_age=max_age, path=COOKIE_PATH, httponly=False,
        secure=secure, samesite="strict",
    )  # fmt: skip


def clear_cookies(response: Response) -> None:
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
    response.delete_cookie(CSRF_COOKIE, path=COOKIE_PATH)


async def current_admin(
    request: Request, svc: Annotated[AuthService, Depends(auth_service)]
) -> Admin:
    """Signed-in admin, or 401. Unsafe methods also need the CSRF double-submit (else 403)."""
    found = await svc.authenticate(request.cookies.get(COOKIE))
    if found is None:
        raise ApiError(401, "UNAUTHENTICATED")
    admin, csrf_hash = found
    if request.method not in SAFE_METHODS and not security.csrf_matches(
        request.headers.get("x-csrf-token"), request.cookies.get(CSRF_COOKIE), csrf_hash
    ):
        raise ApiError(403, "FORBIDDEN")
    request.state.csrf_hash = csrf_hash
    return admin


def require(*roles: str) -> Any:
    """Dependency: signed in (and CSRF-checked) and holding one of `roles`, else 403."""

    async def dep(admin: Annotated[Admin, Depends(current_admin)]) -> Admin:
        if not admin.has(*roles):
            raise ApiError(403, "FORBIDDEN")
        return admin

    return Depends(dep)
