"""Fixtures for schema tests on a THROWAWAY PostgreSQL server.

TEST_DATABASE_URL must point at a disposable server (local Docker / CI service) and use a
superuser, because the tests create databases and switch to app_student / app_admin with
SET ROLE. Never point it at the shared PostgreSQL instance.

Strategy:
  * Once per run: create database `<prefix>_tpl`, run `alembic upgrade head` on it.
  * Per test: CREATE DATABASE ... TEMPLATE <prefix>_tpl, so every test starts from a
    clean, fully migrated schema and may COMMIT freely. Dropped after the test.
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

DB_DIR = Path(__file__).resolve().parent.parent
PREFIX = f"yaa37t_{uuid.uuid4().hex[:8]}"


def _base_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.exit("TEST_DATABASE_URL is not set (throwaway PostgreSQL, superuser)", returncode=2)
    return url


def with_db(url: str, dbname: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "/" + dbname, parts.query, parts.fragment))


def _admin_conn() -> psycopg.Connection:
    return psycopg.connect(with_db(_base_url(), "postgres"), autocommit=True)


def alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, DATABASE_URL=url)
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(DB_DIR / "alembic.ini"), *args],
        env=env, capture_output=True, text=True, check=False,
    )


@pytest.fixture(scope="session")
def template_db() -> str:
    name = f"{PREFIX}_tpl"
    with _admin_conn() as c:
        c.execute(f'CREATE DATABASE "{name}"')
    url = with_db(_base_url(), name)
    res = alembic(url, "upgrade", "head")
    assert res.returncode == 0, res.stderr[-4000:]
    yield name
    with _admin_conn() as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture()
def db_url(template_db: str) -> str:
    name = f"{PREFIX}_{uuid.uuid4().hex[:8]}"
    with _admin_conn() as c:
        c.execute(f'CREATE DATABASE "{name}" TEMPLATE "{template_db}"')
    yield with_db(_base_url(), name)
    with _admin_conn() as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture()
def empty_db_url() -> str:
    """A brand-new database with no migrations applied (for up/down tests)."""
    name = f"{PREFIX}_{uuid.uuid4().hex[:8]}"
    with _admin_conn() as c:
        c.execute(f'CREATE DATABASE "{name}"')
    yield with_db(_base_url(), name)
    with _admin_conn() as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture()
def owner(db_url: str):
    """Owner (migration) connection, manual transactions."""
    with psycopg.connect(db_url) as c:
        yield c


def connect_as(db_url: str, role: str) -> psycopg.Connection:
    c = psycopg.connect(db_url)
    c.execute(f"SET ROLE {role}")
    c.commit()
    return c


@pytest.fixture()
def student(db_url: str):
    c = connect_as(db_url, "app_student")
    yield c
    c.close()


@pytest.fixture()
def admin(db_url: str):
    c = connect_as(db_url, "app_admin")
    yield c
    c.close()


# ---------------------------------------------------------------------------
# Data builders (fixtures-as-code: every test builds exactly the rows it needs)
# ---------------------------------------------------------------------------
FAKE_HASH = "$argon2id$v=19$m=65536,t=3,p=4$dGVzdA$bm90LWEtcmVhbC1oYXNo"


def make_admin(conn, username: str, roles: list[str], active: bool = True) -> str:
    return conn.execute(
        "INSERT INTO admin_user (username, password_hash, roles, active) VALUES (%s, %s, %s, %s) RETURNING id",
        (username, FAKE_HASH, roles, active),
    ).fetchone()[0]


def make_career(conn, author: str, cid: str = "CA_TEST", version: int = 1, release: str = "R1",
                title: str = "Test career", tie_priority: int | None = 1,
                subjects_used: list[str] | None = None,
                second_area: str | None = "PPL") -> None:
    conn.execute(
        """INSERT INTO careers (id, version, release, title, main_area, what_the_work_is,
                                source_url, created_by, updated_by, tie_priority, subjects_used,
                                second_area)
           VALUES (%s, %s, %s, %s, 'HLT', 'Test work.', 'https://example.org/src', %s, %s, %s, %s, %s)""",
        (cid, version, release, title, author, author, tie_priority, subjects_used or [], second_area),
    )


def audit_approve(conn, actor: str, table: str, rid: str, version: int) -> None:
    conn.execute(
        """INSERT INTO audit_log (actor_admin_id, actor, action, target_table, target_id, target_version)
           VALUES (%s, 'tester', 'kb_approve', %s, %s, %s)""",
        (actor, table, rid, version),
    )


def approve(conn, approver: str, table: str, rid: str, version: int, with_audit: bool = True) -> None:
    """What the KB approval service does, in one transaction (caller commits)."""
    conn.execute(
        f"""UPDATE {table} SET status = 'approved', approved_by = %s, checked_by = %s,
                   checked_on = current_date, source_url_opened = true
             WHERE id = %s AND version = %s""",
        (approver, approver, rid, version),
    )
    if with_audit:
        audit_approve(conn, approver, table, rid, version)


@pytest.fixture()
def team(owner):
    """An editor and two fact checkers, committed."""
    ids = {
        "editor": make_admin(owner, "t_editor", ["editor"]),
        "fc_a": make_admin(owner, "t_checker_a", ["fact_checker"]),
        "fc_b": make_admin(owner, "t_checker_b", ["fact_checker"]),
    }
    owner.commit()
    return ids
