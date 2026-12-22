# ruff: noqa: E501, F811  (long SQL strings in seeds; imported fixtures are redefined as args)
"""Admin metrics, review logs, CSV export, nightly purge and determinism replay against a
throwaway PostgreSQL (YAA-85, BE14). Skipped unless TEST_DATABASE_URL is set.

Maps to AC-67 (every metric view answers after a completed scripted session; every AI call has an
`ai_call` row), the CSV formula guard (C9), the 30/90/1-day purge with a frozen clock (C12), one
leader for two workers, and a 100% identical replay of 20 stored profiles.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import psycopg
import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.ai import contracts as c
from app.ai.breaker import Breaker
from app.ai.contracts import AiRequest
from app.ai.gateway import AiGateway, GatewayConfig
from app.ai.openrouter import HttpxTransport
from app.ai.store import PgAiStore
from app.builder import build
from app.builder.core import canonical
from app.config import Settings
from app.jobs.purge import run_purge
from app.jobs.replay import run_replay
from app.jobs.runner import run_maintenance
from app.ratelimit import RateLimiter
from app.safety.masker import mask
from app.session.store import PgSessionStore
from tests.builder.conftest import ENGINE_PERSONAS, CsvSnapshot, golden, load_snapshot
from tests.fakes import FakeRateStore, FrozenClock
from tests.gateway.rig import ALLOWED, MODEL, WordOut, make_prompt, reply
from tests.test_admin_kb_pg import (  # noqa: F401  (fixtures)
    BASE,
    PASSWORD,
    Env,
    _url,
    api,
    env,
    sign_in,
    template_db,
)

pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")

NOW = datetime(2026, 12, 20, 3, 0, tzinfo=UTC)
METRIC_VIEWS = (
    "v_metric_completion v_metric_time_taken v_metric_ai_pass_rate v_metric_determinism "
    "v_metric_fallback_mix v_metric_fallback_sessions v_metric_ai_calls_per_student "
    "v_metric_ai_cap v_metric_ai_hourly v_metric_ai_breaker v_metric_ratings "
    "v_metric_unmatched_ideas v_metric_missing_degrees v_metric_security_events"
).split()


def su(env: Env, sql: str, *args: Any, fetch: bool = False) -> list[tuple[Any, ...]]:
    """Run SQL as the database owner (seeding and checks only)."""
    with psycopg.connect(_url(env.name), autocommit=True) as conn:
        cur = conn.execute(sql, args)
        return cur.fetchall() if fetch else []


def engine_for(env: Env, role: str) -> AsyncEngine:
    url = _url(env.name, role).replace("postgresql://", "postgresql+psycopg://", 1)
    return create_async_engine(url, pool_size=4)


@pytest_asyncio.fixture
async def admin_engine(env: Env) -> AsyncIterator[AsyncEngine]:
    eng = engine_for(env, "app_admin")
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def student_engine(env: Env) -> AsyncIterator[AsyncEngine]:
    eng = engine_for(env, "app_student")
    yield eng
    await eng.dispose()


def give_role(env: Env, name: str, role: str) -> None:
    """The fixture already has the limit of 5 admin users: re-role an existing one."""
    su(env, "UPDATE admin_user SET roles = %s WHERE username = %s", [role], name)


def new_session(env: Env) -> UUID:
    sid = uuid4()
    su(
        env,
        "INSERT INTO session (id, resume_code_hash, expires_at) VALUES (%s, %s, now() + interval '7 days')",
        sid,
        os.urandom(32),
    )
    return sid


def seed_ai_call(env: Env, created_at: datetime, *, session_id: UUID | None = None) -> None:
    su(
        env,
        """INSERT INTO ai_call (session_id, job, attempt, model_requested, prompt_version, prompt_sha,
                                masker_version, input_masked, input_sha, output, status, tokens_in,
                                tokens_out, created_at)
           VALUES (%s, 'word', 1, 'm', '1.0', %s, 'masker@1', '{"student_text":"hello"}', %s,
                   '{"text":"hi"}', 'ok', 10, 5, %s)""",
        session_id,
        "a" * 64,
        "b" * 64,
        created_at,
    )


# ------------------------------------------------------------------------------ AC-67


async def test_ac67_every_metric_view_answers_after_a_completed_scripted_session(
    api: tuple[Env, TestClient], student_engine: AsyncEngine, admin_engine: AsyncEngine
) -> None:
    env, client = api
    env.clock.now = su(env, "SELECT now()", fetch=True)[0][0]
    users = sign_in(env, client, "admin1")
    sid = (
        await PgSessionStore(student_engine).create(
            token_hash=os.urandom(32), code_hash=os.urandom(32), release="R1", now=env.clock.now
        )
    ).id  # type: ignore[union-attr]

    # --- the AI calls: a real gateway on the real PgAiStore, a fake provider behind it
    settings: Settings = env.app.state.settings
    hits: list[int] = []

    def provider(request: httpx.Request) -> httpx.Response:
        hits.append(1)
        return reply({"text": "hi"})

    clock = FrozenClock()
    rstore = FakeRateStore()
    gateway = AiGateway(
        config=GatewayConfig(
            model_conversation=MODEL,
            model_report=MODEL,
            provider_allowlist=(ALLOWED,),
            timeout_conversation_s=2,
            timeout_report_s=2,
        ),
        transport=HttpxTransport(
            api_key="sk-test-not-real",
            client=httpx.AsyncClient(transport=httpx.MockTransport(provider)),
        ),
        store=PgAiStore(student_engine),
        breaker=Breaker(
            RateLimiter(rstore, settings, clock),
            rstore,
            limit=1000,
            rate_limit_key="k",
            clock=clock,
        ),
    )
    for job in (c.WORD, c.WORD, c.REPORT):
        req = AiRequest(
            job=job,
            session_id=sid,
            prompt=make_prompt(job),
            user={"slot": "interest", "student_text": mask("I like drawing")},
            output_model=WordOut,
        )
        assert (await gateway.run(req)).ok
    assert len(hits) == 3  # every call that left the app ...
    [(rows,)] = su(env, "SELECT count(*) FROM ai_call WHERE session_id = %s", sid, fetch=True)
    assert rows == len(hits)  # ... has an ai_call row

    # --- the rest of the scripted session: events, ratings, result, report, fallbacks, logs
    t0 = env.clock.now - timedelta(minutes=12)
    for minute, kind, frm, to, reason in (
        (0, "state_change", "STAGE", "CLARITY_BEFORE", None),
        (3, "fallback", None, None, "word_failed"),
        (5, "mode_switch", None, None, "off_topic"),
        (9, "state_change", "BUILDING", "REPORT", None),
    ):
        su(
            env,
            "INSERT INTO session_event (session_id, at, kind, from_state, to_state, reason) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            sid, t0 + timedelta(minutes=minute), kind, frm, to, reason,
        )  # fmt: skip
    for kind, value in (("clarity_before", 2), ("clarity_after", 4), ("sounds_like_you", 5)):
        su(
            env,
            "INSERT INTO rating (session_id, kind, value) VALUES (%s, %s, %s)",
            sid,
            kind,
            value,
        )
    snapshot = load_snapshot()
    profile = golden("divya")["input"]["profile"]
    built = build(profile, snapshot)
    [(pr_id,)] = su(
        env,
        """INSERT INTO pathway_result (session_id, kind, container, input_hash, output_hash,
                                       kb_version, rules_version)
           VALUES (%s, 'final', %s::jsonb, %s, %s, %s, %s) RETURNING id""",
        sid, canonical(built.container).decode(), built.input_hash, built.output_hash,
        built.kb_version, built.rules_version, fetch=True,
    )  # fmt: skip
    su(env, "INSERT INTO profile (session_id, profile, profile_version) VALUES (%s, %s::jsonb, '1')",
       sid, json.dumps(profile))  # fmt: skip
    su(env, "INSERT INTO report (session_id, pathway_result_id, source, test_version, parts) "
       "VALUES (%s, %s, 'template', '1', '[]')", sid, pr_id)  # fmt: skip
    su(
        env,
        "INSERT INTO unmatched_idea_log (idea_text_masked, stage) VALUES ('a drone pilot', 'studying_12th')",
    )
    su(
        env,
        "INSERT INTO missing_degree_log (degree_text_masked, stage) VALUES ('bsc mariculture', 'college_1_3')",
    )
    su(env, "INSERT INTO security_event (kind, window_start, count) VALUES ('admin_lockout', %s, 1)",
       env.clock.now)  # fmt: skip

    # --- the nightly replay feeds v_metric_determinism
    class Reader:
        async def at(self, version: int) -> CsvSnapshot:
            assert version == snapshot.version
            return snapshot

    res = await run_replay(admin_engine, Reader(), env.clock.now, release="R1")
    assert (res.replayed, res.identical) == (1, 1)

    # --- every metric view returns a value for it
    for view in METRIC_VIEWS:
        rows = su(env, f"SELECT to_jsonb(v) FROM {view} v", fetch=True)  # noqa: S608
        assert rows, f"{view} returned no row"
        assert any(val is not None for val in rows[0][0].values()), f"{view} is all NULL"

    # --- and the endpoint serves them
    r = client.get("/api/admin/metrics")
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["sessions_started"] == 1 and m["finish_rate"] == 1.0
    assert m["distress_stops"] == 0 and m["time_taken_median_s"] > 0
    assert m["sounds_like_you_mean"] == 5 and m["clarity_rise_mean"] == 2
    assert m["clarity_rise_share"] == 1.0 and m["ai_pass_rate"] == 1.0
    assert m["sessions_without_fallback_share"] == 0.0
    assert m["determinism_replay_ok_share"] == 1.0
    assert m["template_reports"] == 1 and m["fallback_counts"]["fallback_event.word_failed"] == 1
    assert (m["unmatched_ideas"], m["missing_degrees"]) == (1, 1)
    assert m["ai_calls_last_hour"] == 3 and m["ai_tokens_last_hour"] == 3 * 60
    assert m["ai_breaker_open"] is False and m["ai_enabled"] is True
    assert m["ai_hourly"][-1]["calls"] == 3
    assert [e["kind"] for e in m["security_events"]] == ["admin_lockout"]
    # aggregates only: no id of any kind anywhere in the payload
    assert str(sid) not in r.text and "trace" not in r.text and "session_id" not in r.text
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", r.text)
    assert users  # signed in


def test_metrics_with_no_data_leaves_measures_out_instead_of_inventing_them(
    api: tuple[Env, TestClient],
) -> None:
    env, client = api
    sign_in(env, client, "editor1")
    m = client.get("/api/admin/metrics").json()
    assert "finish_rate" not in m and "ai_pass_rate" not in m
    assert m["sessions_started"] == 0 and m["ai_calls_last_hour"] == 0


def test_metrics_period_and_bad_dates(api: tuple[Env, TestClient]) -> None:
    env, client = api
    sign_in(env, client, "editor1")
    assert client.get("/api/admin/metrics?from=2026-01-01&to=2026-01-31").status_code == 200
    assert client.get("/api/admin/metrics?from=2026-02-01&to=2026-01-01").status_code == 422
    assert client.get("/api/admin/metrics?from=nope").status_code == 422
    assert client.get("/api/admin/metrics?release=R9").status_code == 422


# ------------------------------------------------------------------------------ logs and CSV


EVIL = ['=HYPERLINK("http://evil")', "+1+1", "-2+3", "@SUM(A1)", "\tTAB", "plain, with comma"]


def test_csv_export_neutralises_formulas_and_json_keeps_the_text(
    api: tuple[Env, TestClient],
) -> None:
    env, client = api
    for t in EVIL:
        su(
            env,
            "INSERT INTO unmatched_idea_log (idea_text_masked, stage) VALUES (%s, 'final_year')",
            t,
        )
    su(env, "INSERT INTO missing_degree_log (degree_text_masked) VALUES ('=cmd|calc')")
    sign_in(env, client, "editor1")

    r = client.get("/api/admin/logs/unmatched-ideas?format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert (
        "attachment" in r.headers["content-disposition"]
        and r.headers["cache-control"] == "no-store"
    )
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["masked_text", "stage", "group", "degree", "created_at"]
    cells = {row[0] for row in rows[1:]}
    assert {"'" + t for t in EVIL[:5]} <= cells and "plain, with comma" in cells
    assert not any(cell.startswith(("=", "+", "-", "@", "\t")) for row in rows for cell in row)

    degrees = list(
        csv.reader(io.StringIO(client.get("/api/admin/logs/missing-degrees?format=csv").text))
    )
    assert degrees[1][0] == "'=cmd|calc"

    j = client.get("/api/admin/logs/unmatched-ideas").json()
    assert {i["masked_text"] for i in j["items"]} >= set(EVIL)  # JSON is data, not a sheet cell
    assert set(j["items"][0]) <= {"masked_text", "stage", "group", "degree", "created_at"}


def test_review_log_paging_unknown_log_and_bad_format(api: tuple[Env, TestClient]) -> None:
    env, client = api
    for i in range(5):
        su(env, "INSERT INTO unmatched_idea_log (idea_text_masked) VALUES (%s)", f"idea {i}")
    sign_in(env, client, "editor1")
    first = client.get("/api/admin/logs/unmatched-ideas?limit=2").json()
    second = client.get(
        f"/api/admin/logs/unmatched-ideas?limit=2&cursor={first['next_cursor']}"
    ).json()
    third = client.get(
        f"/api/admin/logs/unmatched-ideas?limit=2&cursor={second['next_cursor']}"
    ).json()
    got = [i["masked_text"] for p in (first, second, third) for i in p["items"]]
    assert got == [f"idea {i}" for i in (4, 3, 2, 1, 0)] and third["next_cursor"] is None
    assert client.get("/api/admin/logs/unknown").status_code == 404
    assert client.get("/api/admin/logs/unmatched-ideas?format=xml").status_code == 422
    assert client.get("/api/admin/logs/unmatched-ideas?cursor=%21%21").status_code == 422


def test_flagged_sessions_show_a_date_and_no_session_link(api: tuple[Env, TestClient]) -> None:
    env, client = api
    give_role(env, "checker2", "safety_reviewer")
    su(env, "INSERT INTO distress_flag (level, source, masked_excerpt, stage, created_on) "
       "VALUES ('stress', 'ai', 'so [MASKED] tired', 'final_year', '2026-12-01')")  # fmt: skip
    su(
        env,
        "INSERT INTO distress_flag (level, source, masked_excerpt) VALUES ('self_harm', 'both', 'x')",
    )
    editor = sign_in(env, client, "editor1", "checker2")
    assert editor["editor1"].get("/api/admin/flagged-sessions").status_code == 403
    page = editor["checker2"].get("/api/admin/flagged-sessions?limit=1").json()
    assert len(page["items"]) == 1 and page["next_cursor"]
    item = page["items"][0]
    assert set(item) == {"flag_id", "level", "source", "masked_excerpt", "reviewed", "created_on"}
    nxt = (
        editor["checker2"]
        .get(f"/api/admin/flagged-sessions?limit=1&cursor={page['next_cursor']}")
        .json()
    )
    both = [page["items"][0], nxt["items"][0]]
    assert {i["created_on"] for i in both} >= {"2026-12-01"}
    assert all(len(i["created_on"]) == 10 for i in both)  # a date, no time of day
    assert editor["editor1"].get("/api/admin/logs/unmatched-ideas").status_code == 200
    assert editor["checker2"].get("/api/admin/logs/unmatched-ideas").status_code == 403
    assert editor["checker2"].get("/api/admin/metrics").status_code == 200


# ------------------------------------------------------------------------------ purge


async def test_purge_with_a_frozen_clock_removes_exactly_the_expired_rows(
    env: Env, admin_engine: AsyncEngine
) -> None:
    sid = new_session(env)
    day = timedelta(days=1)
    # ai_call: text goes at more than 30 days; the row (metrics) stays
    seed_ai_call(env, NOW - 29 * day, session_id=sid)
    seed_ai_call(env, NOW - 30 * day)  # exactly 30 days: kept
    seed_ai_call(env, NOW - 30 * day - timedelta(minutes=1))
    seed_ai_call(env, NOW - 45 * day)
    # distress_flag: deleted after 90 days (a date)
    for age in (89, 90, 91, 200):
        su(env, "INSERT INTO distress_flag (level, source, masked_excerpt, created_on) "
           "VALUES ('stress', 'ai', %s, %s)", f"age {age}", (NOW - age * day).date())  # fmt: skip
    # rate_limit: windows older than 1 day
    for i, back in enumerate(
        (timedelta(hours=23), timedelta(days=1), timedelta(hours=25), 3 * day)
    ):
        su(env, "INSERT INTO rate_limit (bucket, key_hash, window_start, count) "
           "VALUES ('ai_global', %s, %s, 1)", bytes([i]) * 32, NOW - back)  # fmt: skip
    # security_event: 90 days
    for age in (89, 91):
        su(env, "INSERT INTO security_event (kind, at, window_start) VALUES ('admin_lockout', %s, %s)",
           NOW - age * day, NOW - age * day)  # fmt: skip

    res = await run_purge(admin_engine, NOW)
    assert (res.ai_call_text_cleared, res.distress_flags_deleted) == (2, 2)
    assert (res.rate_limits_deleted, res.security_events_deleted) == (2, 1)

    left = su(env, "SELECT excerpt FROM (SELECT masked_excerpt AS excerpt FROM distress_flag) s ORDER BY 1",
              fetch=True)  # fmt: skip
    assert [r[0] for r in left] == ["age 89", "age 90"]
    calls = su(env, "SELECT created_at, input_masked IS NULL, output IS NULL, text_purged_at, "
               "tokens_in, status FROM ai_call ORDER BY created_at", fetch=True)  # fmt: skip
    assert [(r[1], r[2], r[3] is not None) for r in calls] == [
        (True, True, True), (True, True, True), (False, False, False), (False, False, False)
    ]  # fmt: skip
    assert all(r[4] == 10 and r[5] == "ok" for r in calls)  # metric columns kept
    assert su(env, "SELECT count(*) FROM rate_limit", fetch=True) == [(2,)]
    assert su(env, "SELECT count(*) FROM security_event", fetch=True) == [(1,)]

    # a second run the same night finds nothing, and the audit row holds counts only
    again = await run_purge(admin_engine, NOW)
    assert (again.ai_call_text_cleared, again.distress_flags_deleted) == (0, 0)
    audit = su(
        env,
        "SELECT actor, detail FROM audit_log WHERE action = 'purge_run' ORDER BY id",
        fetch=True,
    )
    assert [a[0] for a in audit] == ["system:purge", "system:purge"]
    assert audit[0][1]["ai_call_text_cleared"] == 2 and "hello" not in json.dumps(audit)

    # a week later the two rows that were 29 and 30 days old are due as well
    later = await run_purge(admin_engine, NOW + timedelta(days=7))
    assert later.ai_call_text_cleared == 2


async def test_purge_refuses_a_naive_clock(admin_engine: AsyncEngine) -> None:
    with pytest.raises(ValueError):
        await run_purge(admin_engine, datetime(2026, 1, 1))  # noqa: DTZ001


async def test_two_workers_run_the_purge_once(env: Env) -> None:
    seed_ai_call(env, NOW - timedelta(days=40))
    settings: Settings = env.app.state.settings
    a, b = engine_for(env, "app_admin"), engine_for(env, "app_admin")
    inside, release = asyncio.Event(), asyncio.Event()

    async def hold() -> None:
        inside.set()
        await release.wait()

    try:
        first = asyncio.create_task(
            run_maintenance(a, None, settings, lambda: NOW, replay=False, while_leader=hold)
        )
        await inside.wait()  # worker A leads and is mid-run
        second = await run_maintenance(b, None, settings, lambda: NOW, replay=False)
        assert second is None  # worker B did not run it
        release.set()
        result = await first
    finally:
        await a.dispose()
        await b.dispose()
    assert result is not None and result.purge.ai_call_text_cleared == 1
    assert su(env, "SELECT count(*) FROM audit_log WHERE action = 'purge_run'", fetch=True) == [
        (1,)
    ]
    # the lock is free again afterwards
    c_ = engine_for(env, "app_admin")
    try:
        assert await run_maintenance(c_, None, settings, lambda: NOW, replay=False) is not None
    finally:
        await c_.dispose()


# ------------------------------------------------------------------------------ replay


class Reader:
    def __init__(self, snap: CsvSnapshot) -> None:
        self.snap = snap

    async def at(self, version: int) -> CsvSnapshot:
        assert version == self.snap.version
        return self.snap


def store_result(env: Env, snap: CsvSnapshot, persona: str, *, tamper: bool = False) -> None:
    profile = golden(persona)["input"]["profile"]
    built = build(profile, snap)
    sid = new_session(env)
    su(env, "INSERT INTO profile (session_id, profile, profile_version) VALUES (%s, %s::jsonb, '1')",
       sid, json.dumps(profile))  # fmt: skip
    su(env,
       """INSERT INTO pathway_result (session_id, kind, container, input_hash, output_hash,
                                      kb_version, rules_version)
          VALUES (%s, 'final', %s::jsonb, %s, %s, %s, %s)""",
       sid, canonical(built.container).decode(), built.input_hash,
       "0" * 64 if tamper else built.output_hash, built.kb_version, built.rules_version)  # fmt: skip


async def test_replay_of_20_stored_profiles_gives_100_percent_identical_hashes(
    env: Env, admin_engine: AsyncEngine
) -> None:
    snap = load_snapshot()
    for i in range(20):
        store_result(env, snap, ENGINE_PERSONAS[i % len(ENGINE_PERSONAS)])
    res = await run_replay(admin_engine, Reader(snap), NOW, release="R1", batch=50)
    assert (res.replayed, res.identical, res.mismatched, res.errors) == (20, 20, 0, 0)
    [row] = su(env, "SELECT replays, identical, mismatches, identical_rate, target_met "
               "FROM v_metric_determinism", fetch=True)  # fmt: skip
    assert row[:3] == (20, 20, 0) and float(row[3]) == 1.0 and row[4] is True
    # already-replayed results are not replayed again
    assert (await run_replay(admin_engine, Reader(snap), NOW, release="R1")).replayed == 0


async def test_replay_reports_a_mismatch_and_the_view_shows_it(
    env: Env, admin_engine: AsyncEngine
) -> None:
    snap = load_snapshot()
    store_result(env, snap, "divya")
    store_result(env, snap, "arjun", tamper=True)
    res = await run_replay(admin_engine, Reader(snap), NOW, release="R1")
    assert (res.identical, res.mismatched) == (1, 1)
    [row] = su(env, "SELECT identical_rate, target_met FROM v_metric_determinism", fetch=True)
    assert float(row[0]) == 0.5 and row[1] is False


async def test_replay_skips_results_built_under_other_rules(
    env: Env, admin_engine: AsyncEngine
) -> None:
    snap = load_snapshot()
    store_result(env, snap, "divya")
    su(env, "UPDATE pathway_result SET rules_version = '0.9'")
    res = await run_replay(admin_engine, Reader(snap), NOW, release="R1")
    assert (res.replayed, res.skipped_rules_version) == (0, 1)


async def test_replay_gives_the_admin_pool_no_profile_and_no_session_id(
    env: Env, admin_engine: AsyncEngine
) -> None:
    snap = load_snapshot()
    store_result(env, snap, "divya")
    async with admin_engine.connect() as conn:
        row = (
            (await conn.execute(text("SELECT * FROM determinism_replay_inputs(10)")))
            .mappings()
            .one()
        )
        assert set(row) == {
            "pathway_result_id",
            "profile",
            "kb_version",
            "rules_version",
            "output_hash",
        }
    for table in ("profile", "pathway_result"):
        async with admin_engine.connect() as conn:
            with pytest.raises(DBAPIError, match="permission denied"):
                await conn.execute(text(f"SELECT 1 FROM {table}"))  # noqa: S608
