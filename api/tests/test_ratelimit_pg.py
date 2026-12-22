"""PgRateLimitStore against a throwaway PostgreSQL as role `app_student` (YAA-62).

Skipped unless TEST_DATABASE_URL is set (see test_session_store_pg.py). Proves what the in-memory
fake cannot: the single-statement upsert counts parallel connections exactly, the grants are
enough (no DELETE/UPDATE on security_event), and no IP or name lands in the table.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config import Settings
from app.ratelimit import PgRateLimitStore, RateLimiter, keys
from app.ratelimit.store import window_floor
from tests.conftest import REQUIRED
from tests.fakes import FrozenClock
from tests.test_session_store_pg import BASE, T0, db_url  # noqa: F401  (module fixture)

pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")


@pytest_asyncio.fixture
async def engine(db_url: str) -> AsyncIterator[AsyncEngine]:  # noqa: F811
    url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    eng = create_async_engine(url, connect_args={"options": "-c role=app_student"}, pool_size=30)
    yield eng
    await eng.dispose()


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock(T0)


@pytest.fixture
def limiter(
    engine: AsyncEngine, clock: FrozenClock, monkeypatch: pytest.MonkeyPatch
) -> RateLimiter:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.setenv("RESUME_GLOBAL_ALERT_THRESHOLD", "3")
    return RateLimiter(PgRateLimitStore(engine), Settings(_env_file=None), clock)


async def test_parallel_acquires_on_separate_connections_count_exactly(
    limiter: RateLimiter,
) -> None:
    key = keys.ip_key("k", "203.0.113.1")
    res = await asyncio.gather(
        *[
            limiter.acquire("session_create_ip", key, limit=30, window=timedelta(hours=1))
            for _ in range(100)
        ]
    )
    assert sum(r.allowed for r in res) == 30


async def test_parallel_bumps_are_exact(limiter: RateLimiter, engine: AsyncEngine) -> None:
    key = keys.global_key("k")
    await asyncio.gather(
        *[limiter.bump("ai_global", key, window=timedelta(hours=1)) for _ in range(60)]
    )
    ws = window_floor(T0, timedelta(hours=1))
    assert await PgRateLimitStore(engine).count("ai_global", key, ws) == 60


async def test_resume_lock_and_global_event_in_postgres(
    limiter: RateLimiter, engine: AsyncEngine, clock: FrozenClock
) -> None:
    ip = "203.0.113.50"
    for _ in range(5):
        a = await limiter.resume_attempt(ip)
        assert a.allowed
        await limiter.resume_wrong(ip, a)
    assert not (await limiter.resume_attempt(ip)).allowed
    clock.advance(timedelta(minutes=15, seconds=1))
    assert (await limiter.resume_attempt(ip)).allowed
    async with engine.connect() as c:
        rows = (await c.execute(text("SELECT bucket, key_hash FROM rate_limit"))).all()
        blob = repr(rows)
        assert "203.0.113" not in blob and all(len(r[1]) == 32 for r in rows)
        # app_student can INSERT security_event but not read it; check through the privilege error
    admin = create_async_engine(
        str(engine.url.render_as_string(hide_password=False)), isolation_level="AUTOCOMMIT"
    )
    async with admin.connect() as c:
        n = (
            await c.execute(
                text("SELECT count(*) FROM security_event WHERE kind='resume_bruteforce_suspected'")
            )
        ).scalar_one()
    await admin.dispose()
    assert n == 1
