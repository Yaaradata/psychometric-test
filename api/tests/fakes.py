"""In-memory `SessionStore` so the API tests need no database (the CI job has none).

It keeps the same rules as PgSessionStore: unique hashes, token NULL when revoked, one event per
change. `events` is exposed so tests can check the session_event log."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from app.session.store import SessionRow


@dataclass
class FakeStore:
    rows: dict[UUID, SessionRow] = field(default_factory=dict)
    tokens: dict[bytes, UUID] = field(default_factory=dict)
    codes: dict[bytes, UUID] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def _event(self, sid: UUID, kind: str, now: datetime, **kw: Any) -> None:
        self.events.append({"session_id": sid, "at": now, "kind": kind, **kw})

    async def create(
        self, *, token_hash: bytes, code_hash: bytes, release: str, now: datetime
    ) -> SessionRow | None:
        if token_hash in self.tokens or code_hash in self.codes:
            return None
        row = SessionRow(
            id=uuid4(), state="NEW", mode="ai", release=release, current_slot=None, last_seq=0,
            questions_used=0, distress_level=None, created_at=now, last_activity_at=now,
            revoked_at=None,
        )  # fmt: skip
        self.rows[row.id] = row
        self.tokens[token_hash] = row.id
        self.codes[code_hash] = row.id
        self._event(row.id, "created", now, to_state="NEW")
        return row

    async def by_token(self, token_hash: bytes) -> SessionRow | None:
        sid = self.tokens.get(token_hash)
        return self.rows[sid] if sid else None

    async def by_code(self, code_hash: bytes) -> SessionRow | None:
        sid = self.codes.get(code_hash)
        return self.rows[sid] if sid else None

    async def rotate_token(self, session_id: UUID, token_hash: bytes, now: datetime) -> None:
        self.tokens = {h: s for h, s in self.tokens.items() if s != session_id}
        self.tokens[token_hash] = session_id
        self.rows[session_id] = replace(
            self.rows[session_id], revoked_at=None, last_activity_at=now
        )
        self._event(session_id, "resumed_by_code", now)

    async def revoke(self, session_id: UUID, now: datetime) -> None:
        had = any(s == session_id for s in self.tokens.values())
        self.tokens = {h: s for h, s in self.tokens.items() if s != session_id}
        if had:
            self.rows[session_id] = replace(self.rows[session_id], revoked_at=now)
            self._event(session_id, "token_revoked", now)

    async def touch(self, session_id: UUID, now: datetime, *, last_seq: int | None = None) -> None:
        row = self.rows[session_id]
        self.rows[session_id] = replace(
            row, last_activity_at=now, last_seq=row.last_seq if last_seq is None else last_seq
        )

    async def mark_expired(self, session_id: UUID, now: datetime) -> None:
        row = self.rows[session_id]
        if row.state != "EXPIRED":
            self.rows[session_id] = replace(row, state="EXPIRED")
            self._event(session_id, "expired", now, from_state=row.state, to_state="EXPIRED")

    def seed(self, session_id: UUID, **changes: Any) -> None:
        """Test helper: set stored fields (e.g. questions_used=5) as if earlier answers ran."""
        self.rows[session_id] = replace(self.rows[session_id], **changes)


class FrozenClock:
    def __init__(self, at: datetime | None = None) -> None:
        self.now = at or datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta
