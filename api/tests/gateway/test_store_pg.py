"""PgAiStore against a throwaway PostgreSQL as role `app_student` (AI2).

Skipped unless TEST_DATABASE_URL is set. Proves what the in-memory store cannot: the budget is
exact under parallel requests (never more than 20 + 1), the 0006 grants are enough (INSERT-only on
ai_call), and a full `ai_call` row passes the 0005 CHECKs.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.ai.store import AiCallRow, PgAiStore
from app.session.store import PgSessionStore
from tests.test_session_store_pg import BASE, T0, db_url  # noqa: F401  (module fixture)

pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")


@pytest_asyncio.fixture
async def engine(db_url: str) -> AsyncIterator[AsyncEngine]:  # noqa: F811
    url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    eng = create_async_engine(url, connect_args={"options": "-c role=app_student"}, pool_size=30)
    yield eng
    await eng.dispose()


async def _session(engine: AsyncEngine):  # type: ignore[no-untyped-def]
    row = await PgSessionStore(engine).create(
        token_hash=os.urandom(32), code_hash=os.urandom(32), release="R1", now=T0
    )
    assert row is not None
    return row.id


async def test_parallel_conversation_reservations_never_pass_20(engine: AsyncEngine) -> None:
    store, sid = PgAiStore(engine), await _session(engine)
    got = await asyncio.gather(*[store.reserve_conversation_call(sid, 20) for _ in range(30)])
    assert sum(r is not None for r in got) == 20
    assert sorted(r.calls_used for r in got if r) == list(range(1, 21))
    # the report slot is separate from the 20
    reports = await asyncio.gather(*[store.reserve_report_call(sid) for _ in range(5)])
    assert sum(r is not None for r in reports) == 1


async def test_tap_only_is_set_once(engine: AsyncEngine) -> None:
    store, sid = PgAiStore(engine), await _session(engine)
    assert await store.set_tap_only(sid, "ai_failures") is True
    assert await store.set_tap_only(sid, "cap") is False


async def test_full_ai_call_row_is_insertable_as_app_student(engine: AsyncEngine) -> None:
    store, sid = PgAiStore(engine), await _session(engine)
    res = await store.reserve_conversation_call(sid, 20)
    assert res is not None
    row_id = await store.insert_call(
        AiCallRow(
            session_id=sid,
            trace_ref=res.trace_ref,
            job="word",
            slot="interest",
            attempt=2,
            model_requested="m",
            model_used="m",
            provider_used="P",
            prompt_version="1.0",
            prompt_sha="a" * 64,
            masker_version="masker@1.0",
            input_masked={"student_text": "hi"},
            input_sha="b" * 64,
            output={"text": "ok"},
            status="ok",
            http_status=200,
            validation_errors=("x",),
            latency_ms=12,
            tokens_in=1,
            tokens_out=2,
            cost_usd=0.0001,
            fallback="none",
        )  # fmt: skip
    )
    assert row_id > 0
    async with engine.connect() as conn:  # app_student cannot read or change ai_call
        with pytest.raises(DBAPIError, match="permission denied"):
            await conn.execute(text("UPDATE ai_call SET status = 'error'"))
