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

    async def advance(self, session_id: UUID, now: datetime, seq: int) -> bool:
        row = self.rows[session_id]
        if row.last_seq != seq - 1:
            return False
        self.rows[session_id] = replace(row, last_activity_at=now, last_seq=seq)
        return True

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


@dataclass
class FakeRateStore:
    """In-memory `RateLimitStore` with the same rules as PgRateLimitStore (one row per
    (bucket, key, window)). `rows` lets tests check what is stored (AC: no raw IPs)."""

    rows: dict[tuple[str, bytes, datetime], dict[str, Any]] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def _row(self, bucket: str, key: bytes, ws: datetime) -> dict[str, Any]:
        return self.rows.setdefault((bucket, key, ws), {"count": 0, "locked_until": None})

    async def reserve(
        self, bucket: str, key: bytes, window_start: datetime, limit: int
    ) -> int | None:
        row = self._row(bucket, key, window_start)
        if row["count"] >= limit:
            return None
        row["count"] += 1
        return int(row["count"])

    async def release(self, bucket: str, key: bytes, window_start: datetime) -> None:
        row = self.rows.get((bucket, key, window_start))
        if row and row["count"] > 0:
            row["count"] -= 1

    async def bump(self, bucket: str, key: bytes, window_start: datetime) -> int:
        row = self._row(bucket, key, window_start)
        row["count"] += 1
        return int(row["count"])

    async def count(self, bucket: str, key: bytes, window_start: datetime) -> int:
        return int(self.rows.get((bucket, key, window_start), {"count": 0})["count"])

    async def lock(self, bucket: str, key: bytes, window_start: datetime, until: datetime) -> None:
        row = self._row(bucket, key, window_start)
        row["locked_until"] = max(row["locked_until"] or until, until)

    async def locked_until(self, bucket: str, key: bytes, now: datetime) -> datetime | None:
        found = [
            r["locked_until"]
            for (b, k, _), r in self.rows.items()
            if b == bucket and k == key and r["locked_until"] and r["locked_until"] > now
        ]
        return max(found) if found else None

    async def clear(self, bucket: str, key: bytes) -> None:
        self.rows = {k: v for k, v in self.rows.items() if k[:2] != (bucket, key)}

    async def security_event(
        self, kind: str, at: datetime, window_start: datetime, count: int, detail: dict[str, Any]
    ) -> bool:
        if any(e["kind"] == kind and e["window_start"] == window_start for e in self.events):
            return False
        self.events.append(
            {"kind": kind, "at": at, "window_start": window_start, "count": count, "detail": detail}
        )
        return True


class SessionRowConversationStore:
    """A `ConversationStore` that reads the fake session rows, like the Postgres one reads
    `session`: the state, slot and counters come from the row the session service owns."""

    def __init__(self, sessions: FakeStore) -> None:
        self._sessions = sessions

    async def load(self, session_id: UUID) -> Any:
        from app.conversation.service import Stored  # noqa: PLC0415
        from app.conversation.state import ConversationState  # noqa: PLC0415

        row = self._sessions.rows.get(session_id)
        if row is None:
            return None
        st = ConversationState(release=row.release)
        st.state, st.mode = row.state, row.mode  # type: ignore[assignment]
        st.current_slot, st.questions_used = row.current_slot, row.questions_used
        stored = Stored(st, row.last_seq)
        stored.base_seq = row.last_seq
        return stored

    async def save(self, session_id: UUID, stored: Any, **_: Any) -> None:
        return None
