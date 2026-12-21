"""Session persistence. `SessionStore` is the interface the service uses; `PgSessionStore` is
the PostgreSQL implementation (role `app_student`: SELECT/INSERT/UPDATE on `session`, INSERT on
`session_event`, no DELETE).

Methods that change the session's lifecycle (create, rotate_token, revoke, mark_expired) also
write their `session_event` row in the same transaction. `advance` is an ordinary student write
and writes no event. Events carry kind and states only. No personal field exists in either table.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

_COLUMNS = (
    "id, state, mode, release, current_slot, last_seq, questions_used, "
    "distress_level, created_at, last_activity_at, revoked_at"
)


@dataclass(frozen=True)
class SessionRow:
    id: UUID
    state: str
    mode: str
    release: str
    current_slot: str | None
    last_seq: int
    questions_used: int
    distress_level: str | None
    created_at: datetime
    last_activity_at: datetime
    revoked_at: datetime | None


class SessionStore(Protocol):
    async def create(
        self, *, token_hash: bytes, code_hash: bytes, release: str, now: datetime
    ) -> SessionRow | None:
        """None when the code or token hash collides (the caller generates new values)."""

    async def by_token(self, token_hash: bytes) -> SessionRow | None: ...

    async def by_code(self, code_hash: bytes) -> SessionRow | None: ...

    async def rotate_token(self, session_id: UUID, token_hash: bytes, now: datetime) -> None:
        """Resume by code: a new token replaces the old one (revoked or not); counts as activity."""

    async def revoke(self, session_id: UUID, now: datetime) -> None:
        """New student: token_hash to NULL, `revoked_at` set. Data stays until expiry."""

    async def advance(self, session_id: UUID, now: datetime, seq: int) -> bool:
        """Student write: set `last_seq = seq` only if it is still `seq - 1`; slides the expiry.
        False when another request got there first (the caller re-reads and replays or gaps)."""

    async def mark_expired(self, session_id: UUID, now: datetime) -> None:
        """Set state EXPIRED once (idempotent)."""


class PgSessionStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create(
        self, *, token_hash: bytes, code_hash: bytes, release: str, now: datetime
    ) -> SessionRow | None:
        async with self._engine.begin() as conn:
            try:
                async with conn.begin_nested():
                    res = await conn.execute(
                        text(
                            "INSERT INTO session (token_hash, resume_code_hash, release, "
                            "created_at, last_activity_at, expires_at) "
                            "VALUES (:t, :c, :r, :now, :now, :now + interval '7 days') "
                            f"RETURNING {_COLUMNS}"
                        ),
                        {"t": token_hash, "c": code_hash, "r": release, "now": now},
                    )
            except IntegrityError:
                return None
            row = _row(res.one())
            await _event(conn, row.id, "created", now, to_state="NEW")
            return row

    async def by_token(self, token_hash: bytes) -> SessionRow | None:
        async with self._engine.connect() as conn:
            res = await conn.execute(
                text(f"SELECT {_COLUMNS} FROM session WHERE token_hash = :t"), {"t": token_hash}
            )
            found = res.first()
            return _row(found) if found else None

    async def by_code(self, code_hash: bytes) -> SessionRow | None:
        async with self._engine.connect() as conn:
            res = await conn.execute(
                text(f"SELECT {_COLUMNS} FROM session WHERE resume_code_hash = :c"),
                {"c": code_hash},
            )
            found = res.first()
            return _row(found) if found else None

    async def rotate_token(self, session_id: UUID, token_hash: bytes, now: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE session SET token_hash = :t, revoked_at = NULL, "
                    "last_activity_at = :now WHERE id = :id"
                ),
                {"t": token_hash, "now": now, "id": session_id},
            )
            await _event(conn, session_id, "resumed_by_code", now)

    async def revoke(self, session_id: UUID, now: datetime) -> None:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "UPDATE session SET token_hash = NULL, revoked_at = :now "
                    "WHERE id = :id AND token_hash IS NOT NULL"
                ),
                {"now": now, "id": session_id},
            )
            if res.rowcount:
                await _event(conn, session_id, "token_revoked", now)

    async def advance(self, session_id: UUID, now: datetime, seq: int) -> bool:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "UPDATE session SET last_activity_at = :now, last_seq = :seq "
                    "WHERE id = :id AND last_seq = :seq - 1"
                ),
                {"now": now, "seq": seq, "id": session_id},
            )
            return bool(res.rowcount)

    async def mark_expired(self, session_id: UUID, now: datetime) -> None:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text("SELECT state FROM session WHERE id = :id FOR UPDATE"), {"id": session_id}
            )
            found = res.first()
            if found is None or found[0] == "EXPIRED":
                return
            await conn.execute(
                text("UPDATE session SET state = 'EXPIRED' WHERE id = :id"), {"id": session_id}
            )
            await _event(conn, session_id, "expired", now, from_state=found[0], to_state="EXPIRED")


def _row(r: Row[tuple[object, ...]]) -> SessionRow:
    m = r._mapping
    return SessionRow(**{k: m[k] for k in SessionRow.__dataclass_fields__})


async def _event(
    conn: AsyncConnection,
    session_id: UUID,
    kind: str,
    now: datetime,
    *,
    from_state: str | None = None,
    to_state: str | None = None,
) -> None:
    await conn.execute(
        text(
            "INSERT INTO session_event (session_id, at, kind, from_state, to_state) "
            "VALUES (:id, :at, :kind, :f, :t)"
        ),
        {"id": session_id, "at": now, "kind": kind, "f": from_state, "t": to_state},
    )
