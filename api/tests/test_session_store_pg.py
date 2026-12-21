"""PgSessionStore against a throwaway PostgreSQL, as role `app_student` (CTO review of PR #19).

Skipped unless TEST_DATABASE_URL is set (a superuser URL on a disposable server: CI service or
local Docker). Never point it at the shared instance. The schema comes from `alembic upgrade
head` in db/ on a fresh database per module.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

import psycopg
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.session.store import PgSessionStore, SessionRow

BASE = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")
DB_DIR = Path(__file__).resolve().parents[2] / "db"
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _with_db(url: str, name: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + name, p.query, p.fragment))


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    assert BASE
    name = f"yaa61_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(_with_db(BASE, "postgres"), autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}"')
    url = _with_db(BASE, name)
    res = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(DB_DIR / "alembic.ini"), "upgrade", "head"],
        env=dict(os.environ, DATABASE_URL=url),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr[-3000:]
    yield url
    with psycopg.connect(_with_db(BASE, "postgres"), autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest_asyncio.fixture
async def engine(db_url: str) -> AsyncIterator[AsyncEngine]:
    # Same driver and role switch as production: every statement runs as app_student.
    url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    eng = create_async_engine(url, connect_args={"options": "-c role=app_student"})
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def admin(db_url: str) -> AsyncIterator[AsyncEngine]:
    """Superuser, only to read `session_event` (app_student has INSERT only on it)."""
    eng = create_async_engine(db_url.replace("postgresql://", "postgresql+psycopg://", 1))
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def store(engine: AsyncEngine) -> PgSessionStore:
    return PgSessionStore(engine)


async def _events(engine: AsyncEngine, sid: UUID) -> list[str]:
    async with engine.connect() as c:
        r = await c.execute(
            text("SELECT kind FROM session_event WHERE session_id = :i ORDER BY id"), {"i": sid}
        )
        return [x[0] for x in r]


async def _new(store: PgSessionStore, n: int = 0) -> tuple[bytes, bytes, SessionRow]:
    t, c = bytes([n]) * 32, bytes([n + 100]) * 32
    row = await store.create(token_hash=t, code_hash=c, release="R1", now=T0)
    assert row is not None
    return t, c, row


async def test_create_maps_columns_and_writes_created_event(
    store: PgSessionStore, engine: AsyncEngine, admin: AsyncEngine
) -> None:
    t, c, row = await _new(store, 1)
    assert row.state == "NEW" and row.mode == "ai" and row.release == "R1"
    assert row.last_seq == 0 and row.revoked_at is None and row.last_activity_at == T0
    by_t, by_c = await store.by_token(t), await store.by_code(c)
    assert by_t is not None and by_t.id == row.id
    assert by_c is not None and by_c.id == row.id
    assert await _events(admin, row.id) == ["created"]
    async with engine.connect() as conn:
        exp = (
            await conn.execute(text("SELECT expires_at FROM session WHERE id=:i"), {"i": row.id})
        ).scalar_one()
    assert exp == T0 + timedelta(days=7)


async def test_create_collision_returns_none_and_leaves_no_row_or_event(
    store: PgSessionStore, engine: AsyncEngine
) -> None:
    t, c, _ = await _new(store, 2)
    assert await store.create(token_hash=t, code_hash=bytes([9]) * 32, release="R2", now=T0) is None
    assert await store.create(token_hash=bytes([8]) * 32, code_hash=c, release="R2", now=T0) is None
    async with engine.connect() as conn:
        n = (
            await conn.execute(text("SELECT count(*) FROM session WHERE release='R2'"))
        ).scalar_one()
    assert n == 0


async def test_rotate_clears_revoked_slides_expiry_and_kills_old_token(
    store: PgSessionStore, engine: AsyncEngine, admin: AsyncEngine
) -> None:
    t, _, row = await _new(store, 3)
    await store.revoke(row.id, T0)
    assert await store.by_token(t) is None
    later = T0 + timedelta(days=3)
    new = bytes([77]) * 32
    await store.rotate_token(row.id, new, later)
    again = await store.by_token(new)
    assert again is not None and again.revoked_at is None and again.last_activity_at == later
    assert await store.by_token(t) is None
    async with engine.connect() as conn:
        exp = (
            await conn.execute(text("SELECT expires_at FROM session WHERE id=:i"), {"i": row.id})
        ).scalar_one()
    assert exp == later + timedelta(days=7)
    assert await _events(admin, row.id) == ["created", "token_revoked", "resumed_by_code"]


async def test_revoke_writes_one_event_and_is_idempotent(
    store: PgSessionStore, engine: AsyncEngine, admin: AsyncEngine
) -> None:
    t, _, row = await _new(store, 4)
    await store.revoke(row.id, T0)
    await store.revoke(row.id, T0)
    assert await store.by_token(t) is None
    assert await _events(admin, row.id) == ["created", "token_revoked"]


async def test_advance_is_conditional_and_slides_expiry(
    store: PgSessionStore, engine: AsyncEngine
) -> None:
    t, _, row = await _new(store, 5)
    when = T0 + timedelta(hours=1)
    assert await store.advance(row.id, when, 1) is True
    assert await store.advance(row.id, when, 1) is False  # same seq again: 0 rows
    assert await store.advance(row.id, when, 3) is False  # a gap: 0 rows
    got = await store.by_token(t)
    assert got is not None and got.last_seq == 1 and got.last_activity_at == when
    async with engine.connect() as conn:
        exp = (
            await conn.execute(text("SELECT expires_at FROM session WHERE id=:i"), {"i": row.id})
        ).scalar_one()
    assert exp == when + timedelta(days=7)


async def test_mark_expired_runs_once(
    store: PgSessionStore, engine: AsyncEngine, admin: AsyncEngine
) -> None:
    t, _, row = await _new(store, 6)
    await store.mark_expired(row.id, T0)
    await store.mark_expired(row.id, T0)
    got = await store.by_token(t)
    assert got is not None and got.state == "EXPIRED"
    assert await _events(admin, row.id) == ["created", "expired"]


async def test_app_student_cannot_delete_sessions(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        with pytest.raises(ProgrammingError):
            await conn.execute(text("DELETE FROM session"))
