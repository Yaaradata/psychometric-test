"""PgMatchStore against a throwaway PostgreSQL, as role `app_student` (CTO review of PR #34).

Skipped unless TEST_DATABASE_URL is set (superuser URL of a disposable server). Live rows are
inserted with triggers off (`session_replication_role = replica`) so the full approval flow is
not needed; the table CHECK constraints still apply.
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
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.matching import CareerMatcher, PgMatchStore

BASE = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")
DB_DIR = Path(__file__).resolve().parents[3] / "db"
ADMIN = "00000000-0000-4000-8000-0000000000a1"


def _with_db(url: str, name: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + name, p.query, p.fragment))


def _career(c: psycopg.Connection, cid: str, title: str, status: str, tie: int) -> None:
    live = status == "approved"
    c.execute(
        "INSERT INTO careers (id, title, main_area, second_area, what_the_work_is, status, "
        "tie_priority, created_by, updated_by, approved_by, approved_at, kb_version_from) "
        "VALUES (%s, %s, 'HLT', 'PPL', 'x', %s, %s, %s, %s, %s, "
        "CASE WHEN %s THEN now() END, CASE WHEN %s THEN 1 END)",
        (cid, title, status, tie, ADMIN, ADMIN, ADMIN if live else None, live, live),
    )


def _alias(c: psycopg.Connection, aid: str, alias: str, ids: list[str]) -> None:
    c.execute(
        "INSERT INTO career_aliases (id, alias_text, maps_to_career_ids, status, created_by, "
        "updated_by, approved_by, approved_at, kb_version_from) "
        "VALUES (%s, %s, %s, 'approved', %s, %s, %s, now(), 1)",
        (aid, alias, ids, ADMIN, ADMIN, ADMIN),
    )


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    assert BASE
    name = f"yaa65_{uuid.uuid4().hex[:8]}"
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
    with psycopg.connect(url, autocommit=True) as c:
        c.execute(
            "INSERT INTO admin_user (id, username, password_hash, roles) "
            "VALUES (%s, 'match_test', '$argon2id$placeholder', ARRAY['editor'])",
            (ADMIN,),
        )
        c.execute("SET session_replication_role = replica")
        _career(c, "CA_VET", "Veterinarian", "approved", 1)
        _career(c, "CA_DOCTOR", "Doctor (MBBS)", "approved", 2)
        _career(c, "CA_MECH_ENG", "Mechanical engineer", "approved", 3)
        _career(c, "CA_DRAFT", "Astronaut", "draft", 4)
        _alias(c, "AL_VETDOC", "veterinary doctor", ["CA_VET"])
        _alias(c, "AL_DOC", "doctor", ["CA_DOCTOR"])
        _alias(c, "AL_SPACE", "astronaut", ["CA_DRAFT"])
    yield url
    with psycopg.connect(_with_db(BASE, "postgres"), autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest_asyncio.fixture
async def engine(db_url: str) -> AsyncIterator[AsyncEngine]:
    url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)
    eng = create_async_engine(url, connect_args={"options": "-c role=app_student"})
    yield eng
    await eng.dispose()


async def test_exact_veterinary_doctor_is_vet(engine: AsyncEngine) -> None:
    r = await CareerMatcher(PgMatchStore(engine)).find("veterinary doctor")
    assert (r.career_ids, r.kind) == (("CA_VET",), "exact")


async def test_fuzzy_enginer_finds_mechanical_engineer(engine: AsyncEngine) -> None:
    r = await CareerMatcher(PgMatchStore(engine)).find("mechanical enginer")
    assert r.kind == "fuzzy" and r.career_ids[0] == "CA_MECH_ENG"


async def test_draft_career_is_never_returned(engine: AsyncEngine) -> None:
    m = CareerMatcher(PgMatchStore(engine))
    for idea in ("astronaut", "i want to be an astronaut", "astronuat"):
        r = await m.find(idea)
        assert "CA_DRAFT" not in r.career_ids
    assert not (await m.find("astronaut")).matched
    assert not (await m.accept_suggested(["CA_DRAFT"])).matched


async def test_log_unmatched_writes_one_row(engine: AsyncEngine, db_url: str) -> None:
    r = await CareerMatcher(PgMatchStore(engine)).match(
        "space pirate", stage="studying_12th", group="pure_sci_bio"
    )
    assert not r.matched
    owner = create_async_engine(db_url.replace("postgresql://", "postgresql+psycopg://", 1))
    async with owner.connect() as c:
        rows = (await c.execute(text("SELECT * FROM unmatched_idea_log"))).mappings().all()
    await owner.dispose()
    assert rows[0]["idea_text_masked"] == "space pirate"
    assert not any("session" in k for k in rows[0])
