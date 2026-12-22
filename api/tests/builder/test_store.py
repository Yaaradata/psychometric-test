"""traced_build span and save_pathway_result. The DB test needs TEST_DATABASE_URL (a throwaway
PostgreSQL, as in tests/test_session_store_pg.py) and runs as role app_student."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
import pytest_asyncio
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.builder import build, canonical
from app.builder import store as store_mod
from app.session.store import PgSessionStore
from tests.builder.conftest import CsvSnapshot, golden

BASE = os.environ.get("TEST_DATABASE_URL")
DB_DIR = Path(__file__).resolve().parents[3] / "db"


def test_traced_build_records_hashes_and_versions_only(
    snapshot: CsvSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(store_mod, "tracer", provider.get_tracer("test"))
    p = golden("divya")["input"]["profile"]
    res = store_mod.traced_build(p, snapshot)
    assert res == build(p, snapshot)
    (span,) = exporter.get_finished_spans()
    attrs = dict(span.attributes or {})
    assert attrs["builder.output_hash"] == res.output_hash
    assert attrs["builder.input_hash"] == res.input_hash
    assert attrs["builder.kb_version"] == 1 and attrs["builder.rules_version"] == "1.0"
    assert attrs["builder.main_career_id"] == "CA_DOCTOR"
    assert not any(str(v) == p["idea"]["text"] for v in attrs.values())


async def test_save_rejects_unknown_kind(snapshot: CsvSnapshot) -> None:
    res = build(golden("divya")["input"]["profile"], snapshot)
    with pytest.raises(ValueError):
        await store_mod.save_pathway_result(None, uuid.uuid4(), "draft", res)  # type: ignore[arg-type]


def _with_db(url: str, name: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + name, p.query, p.fragment))


@pytest.fixture(scope="module")
def db_url() -> Iterator[str]:
    if not BASE:
        pytest.skip("TEST_DATABASE_URL not set (throwaway Postgres)")
    name = f"yaa64_{uuid.uuid4().hex[:8]}"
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


async def test_saved_row_holds_container_hashes_and_versions(
    engine: AsyncEngine, snapshot: CsvSnapshot
) -> None:
    session = await PgSessionStore(engine).create(
        token_hash=b"\x07" * 32,
        code_hash=b"\x08" * 32,
        release="R1",
        now=datetime(2026, 12, 21, tzinfo=UTC),
    )
    assert session is not None
    res = build(golden("karthik")["input"]["profile"], snapshot)
    rid = await store_mod.save_pathway_result(engine, session.id, "final", res)
    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT container, input_hash, output_hash, kb_version, rules_version, kind "
                    "FROM pathway_result WHERE id = :i"
                ),
                {"i": rid},
            )
        ).one()
    assert row.container == json.loads(canonical(res.container))
    assert (row.input_hash, row.output_hash) == (res.input_hash, res.output_hash)
    assert (row.kb_version, row.rules_version, row.kind) == (1, "1.0", "final")
