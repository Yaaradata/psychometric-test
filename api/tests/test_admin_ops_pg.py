# ruff: noqa: E501
"""Admin ops API against a throwaway PostgreSQL, as role `app_admin` (YAA-180).

Skipped unless TEST_DATABASE_URL is set (superuser URL on a disposable server). Covers review
logs, flagged sessions, users, the setup-token and change-password flows, config and metrics,
with the real migrations, grants and triggers.
"""

from __future__ import annotations

import csv
import io
import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.admin import security
from tests.test_admin_kb_pg import BASE, DB_DIR, ORIGIN, PASSWORD, Env, _url

pytestmark = pytest.mark.skipif(not BASE, reason="TEST_DATABASE_URL not set (throwaway Postgres)")
USERS = {
    "editor1": ["editor"],
    "safety1": ["safety_reviewer"],
    "admin1": ["admin"],
    "admin2": ["admin", "editor"],
}


@pytest.fixture(scope="module")
def template_db() -> Iterator[str]:
    name = f"yaa180_tpl_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(_url("postgres"), autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}"')
    res = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(DB_DIR / "alembic.ini"), "upgrade", "head"],
        env=dict(os.environ, DATABASE_URL=_url(name)),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr[-3000:]
    pw_hash = security.hash_password(PASSWORD)
    with psycopg.connect(_url(name), autocommit=True) as c:
        for user, roles in USERS.items():
            c.execute(
                "INSERT INTO admin_user (username, password_hash, roles) VALUES (%s, %s, %s)",
                (user, pw_hash, roles),
            )
    yield name
    with psycopg.connect(_url("postgres"), autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def api(template_db: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Env, TestClient]]:
    name = f"yaa180_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(_url("postgres"), autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{name}" TEMPLATE "{template_db}"')
    env = Env(name, monkeypatch)
    with env.client() as c:
        yield env, c
    with psycopg.connect(_url("postgres"), autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def run(env: Env, sql: str, *args: Any) -> None:
    with psycopg.connect(_url(env.name), autocommit=True) as c:
        c.execute(sql, args)


def signed(env: Env, user: str) -> TestClient:
    c = env.client()
    assert env.login(c, user).status_code == 200
    return c


# ---- review logs -----------------------------------------------------------------------------


def test_review_logs_page_export_csv_and_guard_formulas(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    for i in range(3):
        run(env, "INSERT INTO unmatched_idea_log (idea_text_masked, stage) VALUES (%s, %s)",
            f"=cmd|'idea {i}'", "final_year")  # fmt: skip
    run(env, "INSERT INTO missing_degree_log (degree_text_masked) VALUES ('BSc Foo')")
    c = signed(env, "editor1")
    r = env.call(c, "editor1", "GET", "/logs/unmatched-ideas", params={"limit": 2})
    assert r.status_code == 200
    body = r.json()
    assert len(body["items"]) == 2 and body["next_cursor"]
    assert set(body["items"][0]) <= {"masked_text", "stage", "group", "degree", "created_at"}
    r2 = env.call(
        c, "editor1", "GET", "/logs/unmatched-ideas",
        params={"limit": 2, "cursor": body["next_cursor"]},
    )  # fmt: skip
    assert len(r2.json()["items"]) == 1 and r2.json()["next_cursor"] is None
    csv_r = env.call(c, "editor1", "GET", "/logs/unmatched-ideas", params={"format": "csv"})
    assert csv_r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(csv_r.text)))
    assert rows[0][0] == "masked_text" and all(r[0].startswith("'=") for r in rows[1:])
    d = env.call(c, "editor1", "GET", "/logs/missing-degrees").json()
    assert d["items"][0]["degree"] == "BSc Foo"
    assert env.call(c, "editor1", "GET", "/logs/nope").status_code == 422
    assert (
        env.call(c, "editor1", "GET", "/logs/missing-degrees", params={"limit": 0}).status_code
        == 422
    )
    s = signed(env, "safety1")
    assert env.call(s, "safety1", "GET", "/logs/missing-degrees").status_code == 403


# ---- flagged sessions ------------------------------------------------------------------------


def test_flagged_sessions_are_masked_and_reviewable(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    for i in range(3):
        run(env, "INSERT INTO distress_flag (level, source, masked_excerpt, stage) "
            "VALUES ('stress', 'ai', %s, 'final_year')", f"I feel {i} [x]")  # fmt: skip
    s = signed(env, "safety1")
    r = env.call(s, "safety1", "GET", "/flagged-sessions", params={"limit": 2})
    assert r.status_code == 200
    page = r.json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    item = page["items"][0]
    assert set(item) == {"flag_id", "level", "source", "masked_excerpt", "stage", "reviewed",
                         "created_on"}  # fmt: skip
    assert len(item["created_on"]) == 10  # a date, no time of day
    nxt = env.call(s, "safety1", "GET", "/flagged-sessions", params={"cursor": page["next_cursor"]})
    assert len(nxt.json()["items"]) == 1
    fid = item["flag_id"]
    assert (
        env.call(
            s, "safety1", "POST", f"/flagged-sessions/{fid}/review", json={"note": "ok"}
        ).status_code
        == 204
    )
    assert env.call(s, "safety1", "POST", f"/flagged-sessions/{fid}/review").status_code == 204
    assert env.sql(
        "SELECT reviewed, reviewed_on IS NOT NULL FROM distress_flag WHERE flag_id = %s", fid
    ) == [(True, True)]
    assert (
        env.call(s, "safety1", "POST", f"/flagged-sessions/{uuid.uuid4()}/review").status_code
        == 404
    )
    assert env.call(s, "safety1", "POST", "/flagged-sessions/not-a-uuid/review").status_code == 404
    assert (
        env.call(s, "safety1", "POST", f"/flagged-sessions/{fid}/review", json={"x": 1}).status_code
        == 422
    )
    e = signed(env, "editor1")
    assert env.call(e, "editor1", "GET", "/flagged-sessions").status_code == 403
    assert env.call(e, "editor1", "POST", f"/flagged-sessions/{fid}/review").status_code == 403


# ---- users and passwords ---------------------------------------------------------------------

NEW = {"username": "newbie", "display_name": "New Person", "roles": ["editor"]}


def test_create_user_setup_token_first_password_and_login(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    a = signed(env, "admin1")
    r = env.call(a, "admin1", "POST", "/users", json=NEW)
    assert r.status_code == 201
    out = r.json()
    assert out["user"] == {"username": "newbie", "display_name": "New Person",
                           "roles": ["editor"], "disabled": False, "last_login_at": None}  # fmt: skip
    token = out["setup_token"]
    assert token and out["setup_expires_at"]
    assert env.sql("SELECT count(*) FROM admin_setup_token") == [(1,)]
    assert env.sql("SELECT token_hash = %s FROM admin_setup_token", security.sha256(token)) == [
        (True,)
    ]
    assert env.call(a, "admin1", "POST", "/users", json=NEW).status_code == 409
    assert [u["username"] for u in env.call(a, "admin1", "GET", "/users").json()].count(
        "newbie"
    ) == 1
    # the new user cannot log in before setting a password
    anon = env.client()
    assert env.login(anon, "newbie").status_code == 401
    bad = anon.post("/api/admin/password", headers={"Origin": ORIGIN},
                    json={"setup_token": token, "new_password": "short"})  # fmt: skip
    assert bad.status_code == 422 and "short" not in bad.text
    ok = anon.post("/api/admin/password", headers={"Origin": ORIGIN},
                   json={"setup_token": token, "new_password": "a long enough phrase"})  # fmt: skip
    assert ok.status_code == 204
    again = anon.post("/api/admin/password", headers={"Origin": ORIGIN},
                      json={"setup_token": token, "new_password": "another long phrase"})  # fmt: skip
    assert again.status_code == 401
    assert env.login(anon, "newbie", "a long enough phrase").status_code == 200
    assert env.sql("SELECT count(*) FROM admin_setup_token") == [(0,)]
    acts = env.sql("SELECT action, actor, detail FROM audit_log WHERE action = 'user_create'")
    assert acts == [("user_create", "admin1", {"roles": ["editor"]})]
    assert "token" not in str(env.sql("SELECT detail FROM audit_log"))


def test_expired_setup_token_is_401(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    a = signed(env, "admin1")
    token = env.call(a, "admin1", "POST", "/users", json=NEW).json()["setup_token"]
    env.clock.now += timedelta(hours=49)
    r = env.client().post("/api/admin/password", headers={"Origin": ORIGIN},
                          json={"setup_token": token, "new_password": "a long enough phrase"})  # fmt: skip
    assert r.status_code == 401


def test_the_sixth_active_user_is_409(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    a = signed(env, "admin1")
    for n in ("one", "two"):
        body = {**NEW, "username": f"user_{n}"}
        assert env.call(a, "admin1", "POST", "/users", json=body).status_code in (201, 409)
    r = env.call(a, "admin1", "POST", "/users", json={**NEW, "username": "user_three"})
    assert r.status_code == 409
    assert len(env.call(a, "admin1", "GET", "/users").json()) == 5


def test_user_admin_needs_the_admin_role_and_csrf(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    e = signed(env, "editor1")
    assert env.call(e, "editor1", "GET", "/users").status_code == 403
    assert env.call(e, "editor1", "POST", "/users", json=NEW).status_code == 403
    a = signed(env, "admin1")
    no_csrf = a.post("/api/admin/users", json=NEW, headers={"Origin": ORIGIN})
    assert no_csrf.status_code == 403


def test_role_change_needs_current_password_and_is_audited(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    a = signed(env, "admin1")

    def put(body: dict[str, Any]) -> Any:
        return env.call(a, "admin1", "PUT", "/users/editor1", json=body)

    assert put({"roles": ["editor", "fact_checker"]}).status_code == 422
    assert (
        put(
            {"roles": ["editor", "fact_checker"], "current_password": "wrong wrong wrong"}
        ).status_code
        == 422
    )
    r = put({"roles": ["editor", "fact_checker"], "current_password": PASSWORD})
    assert r.status_code == 200 and r.json()["roles"] == ["editor", "fact_checker"]
    assert PASSWORD not in str(env.sql("SELECT detail FROM audit_log"))
    assert env.sql(
        "SELECT action, actor, target_id FROM audit_log WHERE action = 'user_update'"
    ) == [("user_update", "admin1", "editor1")]
    assert put({"roles": []}).status_code == 422
    assert env.call(a, "admin1", "PUT", "/users/ghost", json={"disabled": True}).status_code == 404


def test_disable_revokes_sessions_and_guards_self_and_last_admin(
    api: tuple[Env, TestClient],
) -> None:
    env, _ = api
    a = signed(env, "admin1")
    e = signed(env, "editor1")
    assert env.call(a, "admin1", "PUT", "/users/admin1", json={"disabled": True}).status_code == 422
    r = env.call(a, "admin1", "PUT", "/users/editor1", json={"disabled": True})
    assert r.status_code == 200 and r.json()["disabled"] is True
    assert e.get("/api/admin/me").status_code == 401
    assert env.login(env.client(), "editor1").status_code == 401
    # admin2 is the only other admin: disabling it leaves admin1, fine; then admin1 is the last
    assert env.call(a, "admin1", "PUT", "/users/admin2", json={"disabled": True}).status_code == 200
    b = signed(env, "admin1")
    r = env.call(
        b,
        "admin1",
        "PUT",
        "/users/admin1",
        json={"roles": ["editor"], "current_password": PASSWORD},
    )
    assert r.status_code == 409  # would leave no active admin


def test_change_password_while_signed_in(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    one, two = signed(env, "editor1"), signed(env, "editor1")
    csrf_one = env.csrf["editor1"]  # the second login replaced it; sessions are independent
    assert csrf_one
    url = "/api/admin/password"
    wrong = one.post(url, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf_one},
                     json={"current_password": "not it not it", "new_password": "a brand new phrase"})  # fmt: skip
    assert wrong.status_code in (422, 403)
    no_csrf = one.post(url, headers={"Origin": ORIGIN},
                       json={"current_password": PASSWORD, "new_password": "a brand new phrase"})  # fmt: skip
    assert no_csrf.status_code == 403
    ok = two.post(url, headers={"Origin": ORIGIN, "X-CSRF-Token": env.csrf["editor1"]},
                  json={"current_password": PASSWORD, "new_password": "a brand new phrase"})  # fmt: skip
    assert ok.status_code == 204
    assert two.get("/api/admin/me").status_code == 200
    assert one.get("/api/admin/me").status_code == 401  # the other session ended
    assert env.login(env.client(), "editor1").status_code == 401
    assert env.login(env.client(), "editor1", "a brand new phrase").status_code == 200
    unauth = env.client().post(url, headers={"Origin": ORIGIN},
                               json={"current_password": PASSWORD, "new_password": "x" * 14})  # fmt: skip
    assert unauth.status_code == 401


# ---- config ----------------------------------------------------------------------------------


def test_config_read_and_update(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    a = signed(env, "admin1")
    cfg = env.call(a, "admin1", "GET", "/config").json()
    assert cfg["release"] == "R1" and cfg["hard_limits"]["max_questions"] == 12
    assert cfg["security"]["app_env"] == "test" and "helpline_block_id" not in cfg
    assert "secret" not in str(cfg).lower() and "pepper" not in str(cfg).lower()

    def put(body: dict[str, Any]) -> Any:
        return env.call(a, "admin1", "PUT", "/config", json=body)

    assert put({"helpline_block_id": "NOPE"}).status_code == 422
    assert put({"release": "R2"}).status_code == 422  # release comes from APP_RELEASE
    assert put({"nonsense": 1}).status_code == 422
    # an approved helpline row (governance triggers off: this test is about the config route)
    run(env, "ALTER TABLE distress_screen_text DISABLE TRIGGER USER")
    run(env, "INSERT INTO distress_screen_text (id, version, status, level, part, text, "
        "created_by, updated_by, approved_by, approved_at, kb_version_from) SELECT 'HELP1', 1, "
        "'approved', 'any', 'helpline_block', 'Call', id, id, id, now(), 1 "
        "FROM admin_user LIMIT 1")  # fmt: skip
    r = put({**cfg, "helpline_block_id": "HELP1"})  # echoing the GET body back is allowed
    assert r.status_code == 200 and r.json()["helpline_block_id"] == "HELP1"
    assert env.call(a, "admin1", "GET", "/config").json()["helpline_block_id"] == "HELP1"
    assert env.sql("SELECT action, detail FROM audit_log WHERE action = 'config_update'") == [
        ("config_update", {"from": None, "to": "HELP1"})
    ]
    e = signed(env, "editor1")
    assert env.call(e, "editor1", "GET", "/config").status_code == 403


# ---- metrics ---------------------------------------------------------------------------------


def test_metrics_on_an_empty_database_and_with_security_events(api: tuple[Env, TestClient]) -> None:
    env, _ = api
    e = signed(env, "editor1")
    r = env.call(e, "editor1", "GET", "/metrics")
    assert r.status_code == 200
    m = r.json()
    assert m["ai_enabled"] is True and m["ai_breaker_open"] is False
    assert m["unmatched_ideas"] == 0 and m["security_events"] == []
    assert "finish_rate" not in m  # no data yet: left out rather than served as 0
    run(
        env,
        "INSERT INTO security_event (kind, window_start, count) VALUES ('admin_lockout', now(), 3)",
    )
    run(env, "INSERT INTO unmatched_idea_log (idea_text_masked) VALUES ('a'), ('a'), ('b')")
    m = env.call(e, "editor1", "GET", "/metrics").json()
    assert (
        m["security_events"][0]["kind"] == "admin_lockout" and m["security_events"][0]["count"] == 3
    )
    assert m["unmatched_ideas"] == 3
    assert (
        env.call(
            e, "editor1", "GET", "/metrics", params={"from": "2020-01-01", "to": "2020-01-02"}
        ).json()["security_events"]
        == []
    )
    assert env.call(e, "editor1", "GET", "/metrics", params={"from": "nope"}).status_code == 422
    assert env.call(e, "editor1", "GET", "/metrics", params={"release": "R9"}).status_code == 422
    s = signed(env, "safety1")
    assert env.call(s, "safety1", "GET", "/metrics").status_code == 200
