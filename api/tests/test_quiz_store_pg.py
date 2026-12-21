"""PgQuizStore against a throwaway PostgreSQL, as role `app_student` (CTO review of PR #35).

Same setup as test_session_store_pg.py: skipped unless TEST_DATABASE_URL is set (a superuser URL
on a disposable server); schema from `alembic upgrade head`, fresh database per module.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

import psycopg
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.quiz.flow import RcQuestion
from app.quiz.store import PgQuizStore, ScoreRow, StoredAnswer
from app.session.store import PgSessionStore

BASE = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")
DB_DIR = Path(__file__).resolve().parents[2] / "db"
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
AREAS = ["BLD", "COD", "SCI", "HLT", "PPL", "CRT", "BIZ", "NUM", "GOV", "NAT"]


def _with_db(url: str, name: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + name, p.query, p.fragment))


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    assert BASE
    name = f"yaa63_{uuid.uuid4().hex[:8]}"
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
    url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    eng = create_async_engine(url, connect_args={"options": "-c role=app_student"})
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def admin(db_url: str) -> AsyncIterator[AsyncEngine]:
    """Superuser: seeds rows app_student cannot write (confirmation_round, KB) and reads back."""
    eng = create_async_engine(db_url.replace("postgresql://", "postgresql+psycopg://", 1))
    yield eng
    await eng.dispose()


@pytest.fixture
def store(engine: AsyncEngine) -> PgQuizStore:
    return PgQuizStore(engine)


async def _session(engine: AsyncEngine, n: int) -> UUID:
    row = await PgSessionStore(engine).create(
        token_hash=bytes([n]) * 32, code_hash=bytes([n + 100]) * 32, release="R1", now=T0
    )
    assert row is not None
    return row.id


def _ans(seq: int, item: str = "Q01", kind: str = "activity", area: str | None = "BLD",
         value: str = "love", points: int | None = 2) -> StoredAnswer:  # fmt: skip
    return StoredAnswer(item, kind, area, value, points, seq)


async def _one(eng: AsyncEngine, sql: str, **p: object) -> list[tuple[object, ...]]:
    async with eng.connect() as c:
        return [tuple(r) for r in (await c.execute(text(sql), p)).all()]


async def test_save_writes_answer_and_session_and_event_on_state_change(
    store: PgQuizStore, engine: AsyncEngine, admin: AsyncEngine
) -> None:
    sid = await _session(engine, 1)
    when = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    ok = await store.save(
        sid, when, _ans(1), from_state="NEW", state="QUIZ", slot="Q02", scores=None
    )
    assert ok is True
    s = await _one(
        admin, "SELECT last_seq, state, current_slot, last_activity_at FROM session WHERE id=:i",
        i=sid,
    )  # fmt: skip
    assert s == [(1, "QUIZ", "Q02", when)]
    assert await store.answers(sid) == [_ans(1)]
    ev = await _one(
        admin, "SELECT from_state, to_state FROM session_event WHERE session_id=:i "
        "AND kind='state_change'", i=sid,
    )  # fmt: skip
    assert ev == [("NEW", "QUIZ")]

    # Same state: no second state_change event.
    ok = await store.save(
        sid, when, _ans(2, "Q02", area="COD", value="okay", points=1),
        from_state="QUIZ", state="QUIZ", slot="Q03", scores=None,
    )  # fmt: skip
    assert ok is True
    ev = await _one(
        admin, "SELECT count(*) FROM session_event WHERE session_id=:i AND kind='state_change'",
        i=sid,
    )  # fmt: skip
    assert ev == [(1,)]
    assert [a.item_id for a in await store.answers(sid)] == ["Q01", "Q02"]


async def test_save_out_of_order_returns_false_and_writes_nothing(
    store: PgQuizStore, engine: AsyncEngine, admin: AsyncEngine
) -> None:
    sid = await _session(engine, 2)
    # Replay of a taken number, and a gap: last_seq is 0, so only seq 1 may be saved.
    for seq in (2, 3):
        ok = await store.save(
            sid, T0, _ans(seq, f"Q{seq:02d}"), from_state="NEW", state="QUIZ", slot="X",
            scores=None,
        )  # fmt: skip
        assert ok is False
    first = await store.save(
        sid, T0, _ans(1), from_state="NEW", state="QUIZ", slot="Q02", scores=None
    )
    assert first is True
    assert not await store.save(
        sid, T0, _ans(1, "Q09"), from_state="QUIZ", state="TIE_BREAK", slot="Y", scores=None
    )
    s = await _one(
        admin, "SELECT last_seq, state, current_slot FROM session WHERE id=:i", i=sid
    )
    assert s == [(1, "QUIZ", "Q02")]
    assert [a.item_id for a in await store.answers(sid)] == ["Q01"]
    ev = await _one(
        admin, "SELECT count(*) FROM session_event WHERE session_id=:i AND kind='state_change'",
        i=sid,
    )  # fmt: skip
    assert ev == [(1,)]


async def test_save_with_scores_writes_ten_interest_score_rows(
    store: PgQuizStore, engine: AsyncEngine
) -> None:
    sid = await _session(engine, 3)
    scores = [
        ScoreRow(a, raw, 8, sc, band, i + 1, i == 9, "normal" if i == 0 else None)
        for i, (a, raw, sc, band) in enumerate(
            zip(
                AREAS,
                [8, 6, 4, 4, 2, 2, 2, 1, 0, 0],
                [100, 75, 50, 50, 25, 25, 25, 13, 0, 0],
                ["high", "high", "medium", "medium", "low", "low", "low", "low", "low", "low"],
                strict=True,
            )
        )
    ]  # fmt: skip
    ok = await store.save(
        sid, T0, _ans(1), from_state="QUIZ", state="TIE_BREAK", slot="T1", scores=scores
    )
    assert ok is True
    rows = await _one(
        engine,
        "SELECT area, raw_points, max_points, score, band, rank, worth_exploring, tie_break "
        "FROM interest_score WHERE session_id=:i ORDER BY rank", i=sid,
    )  # fmt: skip
    assert len(rows) == 10
    assert [r[0] for r in rows] == AREAS and [r[5] for r in rows] == list(range(1, 11))
    assert rows[0][7] == "normal" and rows[9][6] is True and rows[9][4] == "low"


async def test_tie_breaker_and_reality_check_answers_pass_the_table_checks(
    store: PgQuizStore, engine: AsyncEngine
) -> None:
    sid = await _session(engine, 4)
    answers = [
        _ans(1, "Q01"),
        _ans(2, "Q02", "strength", "COD", "strong", None),
        _ans(3, "TB1", "tie_breaker", None, "a", None),
        _ans(4, "TB2", "tie_breaker", "SCI", "b", None),
        _ans(5, "RC1", "reality_check", None, "not_sure", None),
    ]
    for a in answers:
        assert await store.save(
            sid, T0, a, from_state="QUIZ", state="QUIZ", slot="n", scores=None
        )
    assert await store.answers(sid) == answers

    # The CHECKs really bite: a wrong value for the kind, and a strength without an area.
    for bad in (
        _ans(6, "TB3", "tie_breaker", None, "yes", None),
        _ans(6, "Q03", "strength", None, "strong", None),
    ):
        with pytest.raises(DBAPIError):
            await store.save(
                sid, T0, bad, from_state="QUIZ", state="QUIZ", slot="n", scores=None
            )
    # The failed attempts rolled back, including the last_seq bump.
    assert await _one(engine, "SELECT last_seq FROM session WHERE id=:i", i=sid) == [(5,)]


async def test_idea_career_is_none_for_missing_null_or_none(
    store: PgQuizStore, engine: AsyncEngine, admin: AsyncEngine
) -> None:
    async def seed(n: int, choice: str | None) -> UUID:
        sid = await _session(engine, n)
        async with admin.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO confirmation_round (session_id, summary, idea_choices, "
                    "idea_choice) VALUES (:i, '{}'::jsonb, ARRAY['CA_DOCTOR','CA_NURSE'], :c)"
                ),
                {"i": sid, "c": choice},
            )
        return sid

    assert await store.idea_career(await _session(engine, 5)) is None  # no row
    assert await store.idea_career(await seed(6, None)) is None
    assert await store.idea_career(await seed(7, "none")) is None
    assert await store.idea_career(await seed(8, "CA_DOCTOR")) == "CA_DOCTOR"


async def test_reality_set_returns_only_approved_rows_in_q_no_order_as_app_student(
    store: PgQuizStore, admin: AsyncEngine
) -> None:
    rows = [  # (id, status, release, q_no, question)
        ("DD_T_3", "approved", "R1", 3, "third?"),
        ("DD_T_1", "approved", "R1", 1, "first?"),
        ("DD_T_2", "approved", "R1", 2, "second?"),
        ("DD_T_4", "draft", "R1", 4, "draft?"),
        ("DD_T_5", "rejected", "R1", 5, "rejected?"),
        ("DD_T_6", "approved", "R2", 6, "later release?"),
    ]
    async with admin.begin() as c:
        # Seed approved rows directly: skip the approval triggers (superuser, this transaction).
        await c.execute(text("SET LOCAL session_replication_role = replica"))
        for rid, status, rel, q_no, q in rows:
            await c.execute(
                text(
                    "INSERT INTO deep_dive_sets (id, version, status, release, career_id, q_no, "
                    "question, options, created_by, updated_by, approved_by, approved_at, "
                    "kb_version_from) SELECT :id, 1, :st, :rel, 'CA_T', :q_no, :q, "
                    "ARRAY['yes','no'], u, u, "
                    "CASE WHEN :st='approved' THEN u END, "
                    "CASE WHEN :st='approved' THEN now() END, "
                    "CASE WHEN :st='approved' THEN 1 END "
                    "FROM (SELECT gen_random_uuid() AS u) x"
                ),
                {"id": rid, "st": status, "rel": rel, "q_no": q_no, "q": q},
            )
    got = await store.reality_set("CA_T")
    assert got == [RcQuestion("DD_T_1", "first?"), RcQuestion("DD_T_2", "second?"),
                   RcQuestion("DD_T_3", "third?")]  # fmt: skip
    assert await store.reality_set("CA_NONE") == []
