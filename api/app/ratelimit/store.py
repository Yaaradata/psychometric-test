"""Counter storage. `RateLimitStore` is the interface; `PgRateLimitStore` is the PostgreSQL
implementation (fixed windows in `rate_limit`, one atomic statement per change, ADR-0010).

Works with either DB role: `app_student` (SELECT/INSERT/UPDATE on `rate_limit`, INSERT on
`security_event`) or `app_admin` (admin login). Rows hold only a bucket name, an HMAC digest,
a window start, a count and a lock time. No IP, username or session id.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


class RateLimitStore(Protocol):
    async def reserve(
        self, bucket: str, key: bytes, window_start: datetime, limit: int
    ) -> int | None:
        """Atomically add 1 if the window count is below `limit`. Returns the new count, or
        None when the window is already full (nothing is added)."""

    async def release(self, bucket: str, key: bytes, window_start: datetime) -> None:
        """Give one reservation back (the try turned out to be fine). Never below 0."""

    async def bump(self, bucket: str, key: bytes, window_start: datetime) -> int:
        """Add 1 without a limit; returns the new count."""

    async def count(self, bucket: str, key: bytes, window_start: datetime) -> int: ...

    async def lock(self, bucket: str, key: bytes, window_start: datetime, until: datetime) -> None:
        """Set `locked_until` on the window row (keeps the later value)."""

    async def locked_until(self, bucket: str, key: bytes, now: datetime) -> datetime | None:
        """Latest `locked_until` in the future for this key, across windows, else None."""

    async def clear(self, bucket: str, key: bytes) -> None:
        """Forget every window and lock for this key (a successful admin login)."""

    async def security_event(
        self, kind: str, at: datetime, window_start: datetime, count: int, detail: dict[str, Any]
    ) -> bool:
        """One row per (kind, window). True when this call wrote it."""


class PgRateLimitStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def reserve(
        self, bucket: str, key: bytes, window_start: datetime, limit: int
    ) -> int | None:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "INSERT INTO rate_limit (bucket, key_hash, window_start, count) "
                    "SELECT :b, :k, :w, 1 WHERE :lim > 0 "
                    "ON CONFLICT (bucket, key_hash, window_start) DO UPDATE "
                    "SET count = rate_limit.count + 1 WHERE rate_limit.count < :lim "
                    "RETURNING count"
                ),
                {"b": bucket, "k": key, "w": window_start, "lim": limit},
            )
            row = res.first()
            return int(row[0]) if row else None

    async def release(self, bucket: str, key: bytes, window_start: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE rate_limit SET count = count - 1 "
                    "WHERE bucket = :b AND key_hash = :k AND window_start = :w AND count > 0"
                ),
                {"b": bucket, "k": key, "w": window_start},
            )

    async def bump(self, bucket: str, key: bytes, window_start: datetime) -> int:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "INSERT INTO rate_limit (bucket, key_hash, window_start, count) "
                    "VALUES (:b, :k, :w, 1) "
                    "ON CONFLICT (bucket, key_hash, window_start) DO UPDATE "
                    "SET count = rate_limit.count + 1 RETURNING count"
                ),
                {"b": bucket, "k": key, "w": window_start},
            )
            return int(res.scalar_one())

    async def count(self, bucket: str, key: bytes, window_start: datetime) -> int:
        async with self._engine.connect() as conn:
            res = await conn.execute(
                text(
                    "SELECT count FROM rate_limit "
                    "WHERE bucket = :b AND key_hash = :k AND window_start = :w"
                ),
                {"b": bucket, "k": key, "w": window_start},
            )
            row = res.first()
            return int(row[0]) if row else 0

    async def lock(self, bucket: str, key: bytes, window_start: datetime, until: datetime) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO rate_limit (bucket, key_hash, window_start, count, locked_until) "
                    "VALUES (:b, :k, :w, 0, :u) "
                    "ON CONFLICT (bucket, key_hash, window_start) DO UPDATE "
                    "SET locked_until = GREATEST(rate_limit.locked_until, EXCLUDED.locked_until)"
                ),
                {"b": bucket, "k": key, "w": window_start, "u": until},
            )

    async def locked_until(self, bucket: str, key: bytes, now: datetime) -> datetime | None:
        async with self._engine.connect() as conn:
            res = await conn.execute(
                text(
                    "SELECT max(locked_until) FROM rate_limit "
                    "WHERE bucket = :b AND key_hash = :k AND locked_until > :now"
                ),
                {"b": bucket, "k": key, "now": now},
            )
            found = res.scalar_one_or_none()
            return found if isinstance(found, datetime) else None

    async def clear(self, bucket: str, key: bytes) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM rate_limit WHERE bucket = :b AND key_hash = :k"),
                {"b": bucket, "k": key},
            )

    async def security_event(
        self, kind: str, at: datetime, window_start: datetime, count: int, detail: dict[str, Any]
    ) -> bool:
        # Bare ON CONFLICT: a conflict target needs SELECT, and app_student has INSERT only.
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "INSERT INTO security_event (kind, at, window_start, count, detail) "
                    "VALUES (:kind, :at, :w, :n, CAST(:d AS jsonb)) "
                    "ON CONFLICT DO NOTHING"
                ),
                {"kind": kind, "at": at, "w": window_start, "n": count, "d": _json(detail)},
            )
            return bool(res.rowcount)


def _json(value: dict[str, Any]) -> str:
    return json.dumps(value, separators=(",", ":"))


def window_floor(now: datetime, window: timedelta) -> datetime:
    """Start of the fixed window that contains `now` (aligned to the Unix epoch, UTC)."""
    seconds = int(window.total_seconds())
    return datetime.fromtimestamp(int(now.timestamp()) // seconds * seconds, tz=now.tzinfo)
