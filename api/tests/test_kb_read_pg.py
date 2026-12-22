"""PgKbSource + KbReadService against a throwaway PostgreSQL, as role `app_student` (YAA-60).

Skipped unless TEST_DATABASE_URL is set (superuser URL on a disposable server). Covers the
acceptance list: draft never in the snapshot (AC-65), superseded row only in the old snapshot,
R1 snapshot has no R2 rows, equal on reload, and no student grant on KB base tables.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.kb.read import KB_TABLES, KbReadService, PgKbSource, SnapshotNotFound

BASE = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")
DB_DIR = Path(__file__).resolve().parents[2] / "db"


def _with_db(url: str, name: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + name, p.query, p.fragment))


@pytest.fixture
def db_url() -> Iterator[str]:
    assert BASE
    name = f"yaa60_{uuid.uuid4().hex[:8]}"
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


@pytest.fixture
def owner(db_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(db_url, autocommit=True) as c:
        yield c


@pytest_asyncio.fixture
async def student(db_url: str) -> AsyncIterator[AsyncEngine]:
    url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    eng = create_async_engine(url, connect_args={"options": "-c role=app_student"})
    yield eng
    await eng.dispose()


HASH = "$argon2id$v=19$m=65536,t=3,p=4$dGVzdA$bm90LWEtcmVhbC1oYXNo"


class Kb:
    """Builds draft/approved KB rows the way the approval service does (caller is superuser)."""

    def __init__(self, c: psycopg.Connection) -> None:
        self.c = c
        self.editor = self._admin("kb_editor", "editor")
        self.fc = self._admin("kb_checker", "fact_checker")

    def _admin(self, name: str, role: str) -> str:
        row = self.c.execute(
            "INSERT INTO admin_user (username, password_hash, roles) VALUES (%s, %s, %s) "
            "RETURNING id",
            (name, HASH, [role]),
        ).fetchone()
        assert row is not None
        return str(row[0])

    def career(
        self, cid: str, version: int = 1, release: str = "R1", tie: int = 1, title: str = "T"
    ) -> None:
        self.c.execute(
            """INSERT INTO careers (id, version, release, title, main_area, what_the_work_is,
                   source_url, created_by, updated_by, tie_priority, second_area)
               VALUES (%s,%s,%s,%s,'HLT','Work.','https://example.org/s',%s,%s,%s,'PPL')""",
            (cid, version, release, title, self.editor, self.editor, tie),
        )

    def approve(self, cid: str, version: int = 1) -> None:
        with self.c.transaction():
            self.c.execute(
                """UPDATE careers SET status='approved', approved_by=%s, checked_by=%s,
                          checked_on=current_date, source_url_opened=true
                    WHERE id=%s AND version=%s""",
                (self.fc, self.fc, cid, version),
            )
            self.c.execute(
                """INSERT INTO audit_log (actor_admin_id, actor, action, target_table, target_id,
                                          target_version)
                   VALUES (%s,'t','kb_approve','careers',%s,%s)""",
                (self.fc, cid, version),
            )


@pytest.fixture
def kb(owner: psycopg.Connection) -> Kb:
    return Kb(owner)


def _svc(eng: AsyncEngine, release: str = "R1") -> KbReadService:
    return KbReadService(PgKbSource(eng, release), release, recheck_s=0)


async def test_draft_never_appears_in_any_snapshot(kb: Kb, student: AsyncEngine) -> None:
    kb.career("CA_LIVE")
    kb.approve("CA_LIVE")
    kb.career("CA_DRAFT", tie=2)  # stays a draft
    svc = _svc(student)
    snap = await svc.current()
    assert [r["id"] for r in snap.careers] == ["CA_LIVE"]
    assert [r["id"] for r in (await svc.at(1)).careers] == ["CA_LIVE"]
    assert set(snap.tables) == set(KB_TABLES)
    assert "status" not in snap.careers[0] and "created_by" not in snap.careers[0]


async def test_superseded_row_only_in_the_old_snapshot(kb: Kb, student: AsyncEngine) -> None:
    kb.career("CA_X", title="First")
    kb.approve("CA_X")
    svc = _svc(student)
    old = await svc.current()
    kb.career("CA_X", version=2, title="Second")
    kb.approve("CA_X", version=2)
    new = await svc.current()  # version bump seen (recheck_s=0)
    assert (old.version, new.version) == (1, 2)
    assert [(r["title"], r["version"]) for r in new.careers] == [("Second", 2)]
    replay = await _svc(student).at(1)  # fresh service: rebuilt from the DB
    assert [(r["title"], r["version"]) for r in replay.careers] == [("First", 1)]
    assert replay == old


async def test_r1_snapshot_has_no_r2_rows_and_r2_has_both(kb: Kb, student: AsyncEngine) -> None:
    kb.career("CA_R1")
    kb.career("CA_R2", release="R2", tie=2)
    kb.approve("CA_R1")
    kb.approve("CA_R2")
    r1, r2 = await _svc(student, "R1").current(), await _svc(student, "R2").current()
    assert [r["id"] for r in r1.careers] == ["CA_R1"]
    assert [r["id"] for r in r2.careers] == ["CA_R1", "CA_R2"]
    for t in KB_TABLES:
        assert all(row["release"] == "R1" for row in r1.table(t)), t


async def test_loading_twice_gives_equal_objects(kb: Kb, student: AsyncEngine) -> None:
    kb.career("CA_E")
    kb.approve("CA_E")
    a, b = await _svc(student).current(), await _svc(student).current()
    assert a is not b and a == b


async def test_unknown_snapshot_is_not_found(student: AsyncEngine) -> None:
    with pytest.raises(SnapshotNotFound):
        await _svc(student).at(5)


async def test_student_pool_cannot_read_kb_base_tables(kb: Kb, student: AsyncEngine) -> None:
    kb.career("CA_D")  # draft
    async with student.connect() as conn:
        for table in KB_TABLES:
            with pytest.raises(ProgrammingError, match="permission denied"):
                await conn.execute(text(f"SELECT * FROM {table}"))  # noqa: S608
            await conn.rollback()
        # and the only door that reaches non-live rows refuses drafts
        rows = (await conn.execute(text("SELECT kb_rows_at('careers', 0)"))).all()
        assert rows == []


async def test_kb_tables_constant_matches_the_database(owner: psycopg.Connection) -> None:
    db = {r[0] for r in owner.execute("SELECT table_name FROM kb_tables")}
    assert db == set(KB_TABLES)
