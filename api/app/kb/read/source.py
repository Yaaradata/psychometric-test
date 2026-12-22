"""Where snapshots come from: the student pool, through kb_current_snapshot() and kb_rows_at().

One REPEATABLE READ, READ ONLY transaction per load, so every table is read at the same
instant. The student role has no grant on any KB base table; kb_rows_at (migration 0011) is
the only way to see superseded rows, and it never returns drafts (AC-65).
"""

from __future__ import annotations

from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.kb.read.snapshot import KB_TABLES


class SnapshotMissing(Exception):
    """The database has no snapshot with that number."""


class KbSource(Protocol):
    async def current_version(self) -> int: ...

    async def load(self, version: int | None) -> tuple[int, dict[str, list[dict[str, Any]]]]:
        """Raw rows for `version` (None = newest, decided inside the same transaction)."""
        ...


class PgKbSource:
    def __init__(self, engine: AsyncEngine, release: str) -> None:
        if release not in ("R1", "R2"):
            raise ValueError("release must be R1 or R2")
        self._engine = engine
        self._release = release

    async def current_version(self) -> int:
        async with self._engine.connect() as conn:
            await self._set_release(conn)
            return int((await conn.execute(text("SELECT kb_current_snapshot()"))).scalar_one())

    async def load(self, version: int | None) -> tuple[int, dict[str, list[dict[str, Any]]]]:
        async with self._engine.connect() as conn:
            await conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            await self._set_release(conn)
            newest = int((await conn.execute(text("SELECT kb_current_snapshot()"))).scalar_one())
            n = newest if version is None else version
            if n < 0 or n > newest:
                raise SnapshotMissing(n)
            raw: dict[str, list[dict[str, Any]]] = {}
            for table in KB_TABLES:
                res = await conn.execute(
                    text("SELECT r FROM kb_rows_at(:t, :n) AS r"), {"t": table, "n": n}
                )
                raw[table] = [row[0] for row in res]
            return n, raw

    async def _set_release(self, conn: Any) -> None:
        # Per transaction (is_local): the pool's connection keeps no release between uses.
        await conn.execute(text("SELECT set_config('app.release', :r, true)"), {"r": self._release})
