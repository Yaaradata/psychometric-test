"""One leader per job run, chosen with a Postgres session-level advisory lock (architecture §2).

Several api workers each run the scheduler; the one that gets the lock runs the job, the others
skip it. The lock lives on one dedicated connection for the length of the run, so a crashed
worker frees it when its connection drops.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

# Fixed 64-bit keys (random constants): one lock per job family, shared by every worker.
MAINTENANCE_LOCK_KEY = 0x6367_6D61_696E_0001


@asynccontextmanager
async def leader(engine: AsyncEngine, key: int = MAINTENANCE_LOCK_KEY) -> AsyncIterator[bool]:
    """Yield True if this caller now holds the lock (and keep it until the block ends)."""
    async with engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        got = bool(
            (await conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": key})).scalar()
        )
        try:
            yield got
        finally:
            if got:
                try:
                    await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
                except Exception:
                    # Never hand a connection that may still hold the lock back to the pool.
                    await conn.invalidate()
                    raise
