"""Sessions and resume (YAA-61): AC-01, AC-02, AC-03, AC-06, FR-01..06, ADR-0006."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from app.ai.fake import FakeGateway
from app.config import Settings
from app.conversation.ai import ConversationAi
from app.conversation.controller import Controller
from app.conversation.service import ConversationService
from app.conversation.slots import Catalogue
from app.main import create_app
from app.ratelimit import RateLimiter
from app.routers.sessions import service, token_from
from app.session import codes
from app.session.service import SessionService
from app.session.store import SessionRow
from tests.conftest import REQUIRED
from tests.fakes import FakeRateStore, FakeStore, FrozenClock, SessionRowConversationStore

ORIGIN = {"Origin": "https://localhost:3000"}


class Env:
    def __init__(self, client: TestClient, store: FakeStore, clock: FrozenClock) -> None:
        self.client, self.store, self.clock = client, store, clock

    def create(self) -> tuple[str, str]:
        """Returns (token, code). The token comes from the Set-Cookie header (HttpOnly)."""
        r = self.client.post("/api/sessions", headers=ORIGIN)
        assert r.status_code == 201, r.text
        token = re.search(r"cg_session=([^;]+)", r.headers["set-cookie"])
        assert token
        self.client.cookies.clear()
        return token.group(1), str(r.json()["resume_code"])

    def only_row(self) -> SessionRow:
        (row,) = self.store.rows.values()
        return row


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    _required_env(monkeypatch)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    settings = Settings(_env_file=None)
    app = create_app(settings)
    store, clock = FakeStore(), FrozenClock()
    app.state.session_service = SessionService(store, settings, clock)
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, clock)
    app.state.conversation_service = ConversationService(
        SessionRowConversationStore(store),
        Controller(Catalogue(), ConversationAi(FakeGateway(), {})),
        clock,
    )
    with TestClient(app) as client:
        yield Env(client, store, clock)


def get_me(e: Env, token: str) -> Any:
    return e.client.get("/api/sessions/me", headers={"X-Session": token})


# ---------------------------------------------------------------- AC-01


def test_code_uses_the_alphabet_and_has_six_characters() -> None:
    for _ in range(500):
        code = codes.generate_code()
        assert len(code) == 6
        assert set(code) <= set("ABCDEFGHJKMNPQRSTUVWXYZ23456789")
    assert not set("ILO01") & set(codes.ALPHABET)


def test_create_returns_code_once_and_no_personal_field(env: Env) -> None:
    r = env.client.post("/api/sessions", headers=ORIGIN)
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"resume_code", "expires_at", "view"}
    assert codes.is_valid_code(body["resume_code"])
    assert body["view"]["state"] == "NEW"
    assert "resume_code" not in body["view"]
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Path=/api" in cookie and "SameSite=lax" in cookie
    assert body["resume_code"] not in cookie
    # What is stored: hashes only, and no personal field on the row.
    row = env.only_row()
    personal = {"name", "email", "phone", "ip", "user_agent", "school", "city", "text"}
    assert not personal & set(row.__dataclass_fields__)
    assert list(env.store.codes) != [body["resume_code"].encode()]
    assert len(next(iter(env.store.codes))) == 32 and len(next(iter(env.store.tokens))) == 32


def test_create_ignores_a_body_with_personal_fields(env: Env) -> None:
    r = env.client.post("/api/sessions", headers=ORIGIN, json={"name": "A", "phone": "9876543210"})
    assert r.status_code == 201
    assert "name" not in json.dumps(r.json())


def _required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")


def test_secure_cookie_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    _required_env(monkeypatch)
    monkeypatch.setenv("APP_ENV", "test")
    settings = Settings(_env_file=None)
    app = create_app(settings)
    app.state.session_service = SessionService(FakeStore(), settings, FrozenClock())
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, FrozenClock())
    with TestClient(app) as c:
        r = c.post("/api/sessions", headers=ORIGIN)
    assert "Secure" in r.headers["set-cookie"]


# ---------------------------------------------------------------- AC-02 / FR-06


def test_resume_on_another_client_after_5_answers_waits_for_continue(env: Env) -> None:
    token, code = env.create()
    sid = env.only_row().id
    env.store.seed(
        sid, state="CONVERSATION", questions_used=5, last_seq=5, current_slot="education.group"
    )
    env.clock.advance(timedelta(hours=2))

    other = TestClient(env.client.app)  # a different browser: no cookies
    r = other.post("/api/sessions/resume", headers=ORIGIN, json={"code": code.lower()})
    assert r.status_code == 200, r.text
    view = r.json()
    assert view["step"] == {"kind": "welcome_back", "text": "Welcome back. Continue?"}
    assert view["progress"]["questions_used"] == 5
    new_token = re.search(r"cg_session=([^;]+)", r.headers["set-cookie"])
    assert new_token and new_token.group(1) != token
    assert code not in r.text

    # Not continued automatically: GET /me still asks.
    again = other.get("/api/sessions/me")
    assert again.json()["step"]["kind"] == "welcome_back"

    # Only the Continue tap hands back the 6th question.
    cont = other.post("/api/sessions/me/continue", headers=ORIGIN, json={"client_seq": 6})
    assert cont.status_code == 200
    assert cont.json()["step"]["slot"] == "education.group"
    assert cont.json()["step"]["kind"] == "question"
    assert cont.json()["last_seq"] == 6

    # The old browser's token was rotated out.
    assert get_me(env, token).status_code == 401
    assert [e["kind"] for e in env.store.events] == ["created", "resumed_by_code"]


def test_continue_replay_and_gap(env: Env) -> None:
    token, _ = env.create()
    h = {**ORIGIN, "X-Session": token}
    assert env.client.post("/api/sessions/me/continue", headers=h, json={"client_seq": 3}).json()[
        "error"
    ]["details"] == {"expected_seq": 1}
    ok = env.client.post("/api/sessions/me/continue", headers=h, json={"client_seq": 1})
    assert ok.status_code == 200
    replay = env.client.post("/api/sessions/me/continue", headers=h, json={"client_seq": 1})
    assert replay.json()["replayed"] is True
    bad = env.client.post("/api/sessions/me/continue", headers=h, json={"client_seq": 0})
    assert bad.status_code == 422 and "client_seq" in json.dumps(bad.json())


def test_distress_pause_cannot_be_left_by_continue(env: Env) -> None:
    token, _ = env.create()
    env.store.seed(
        env.only_row().id, state="PAUSED_DISTRESS", distress_level="self_harm", last_seq=2
    )
    r = env.client.post(
        "/api/sessions/me/continue", headers={**ORIGIN, "X-Session": token}, json={"client_seq": 3}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "SESSION_PAUSED"
    assert r.json()["error"]["details"]["view"]["step"]["kind"] == "distress"


# ---------------------------------------------------------------- AC-03


def _guarded_report(env: Env) -> None:
    """A stand-in for the report route: any route that depends on `authenticate` is closed."""
    app: FastAPI = env.client.app  # type: ignore[assignment]

    async def report(request: Request, svc: SessionService = Depends(service)) -> dict[str, str]:  # noqa: B008
        await svc.authenticate(token_from(request))
        return {"report": "open"}

    app.add_api_route("/api/sessions/me/report-probe", report)


def test_code_refused_after_7_days_and_report_closed(env: Env) -> None:
    _guarded_report(env)
    token, code = env.create()
    h = {"X-Session": token}
    env.clock.advance(timedelta(days=6, hours=23))
    assert env.client.get("/api/sessions/me/report-probe", headers=h).status_code == 200

    # Rolling expiry: the read above is not activity, the continue tap is.
    env.clock.advance(timedelta(days=7, minutes=1))
    r = env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": code})
    assert r.status_code == 410
    assert r.json()["error"]["code"] == "SESSION_EXPIRED"
    assert "Start fresh" in r.json()["error"]["message"]
    assert env.client.get("/api/sessions/me/report-probe", headers=h).status_code == 410
    assert get_me(env, token).status_code == 410
    assert env.only_row().state == "EXPIRED"
    assert [e["kind"] for e in env.store.events].count("expired") == 1  # logged once


def test_expiry_slides_from_last_activity_and_boundary(env: Env) -> None:
    token, code = env.create()
    h = {**ORIGIN, "X-Session": token}
    env.clock.advance(timedelta(days=6))
    assert (
        env.client.post("/api/sessions/me/continue", headers=h, json={"client_seq": 1}).status_code
        == 200
    )
    env.clock.advance(timedelta(days=6))  # 12 days after creation, 6 after activity
    assert get_me(env, token).status_code == 200
    env.clock.advance(timedelta(days=1))  # exactly 7 days after activity: still open
    assert get_me(env, token).status_code == 200
    env.clock.advance(timedelta(minutes=1))  # + 1 minute: refused
    r = env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": code})
    assert r.status_code == 410


# ---------------------------------------------------------------- AC-06 / FR-05


def test_new_student_revokes_the_token_and_start_gives_a_new_session(env: Env) -> None:
    token, code = env.create()
    h = {**ORIGIN, "X-Session": token}
    d = env.client.delete("/api/sessions/me", headers=h)
    assert d.status_code == 204
    assert "cg_session=" in d.headers["set-cookie"] and "Max-Age=0" in d.headers["set-cookie"]
    assert get_me(env, token).status_code == 401  # a copied cookie is dead
    # idempotent, also for unknown tokens
    assert env.client.delete("/api/sessions/me", headers=h).status_code == 204
    assert (
        env.client.delete("/api/sessions/me", headers={**ORIGIN, "X-Session": "nope"}).status_code
        == 204
    )
    assert env.client.delete("/api/sessions/me", headers=ORIGIN).status_code == 204

    token2, code2 = env.create()
    assert token2 != token and code2 != code
    assert len(env.store.rows) == 2  # the old data stays until expiry
    assert get_me(env, token2).status_code == 200
    # ... and the old code still reopens the old session (ADR-0006).
    r = env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": code})
    assert r.status_code == 200
    kinds = [e["kind"] for e in env.store.events]
    assert kinds.count("token_revoked") == 1


def test_unknown_missing_and_revoked_tokens_are_401_and_never_adopted(env: Env) -> None:
    for headers in ({}, {"X-Session": "forged-by-client"}, {"X-Session": ""}):
        assert env.client.get("/api/sessions/me", headers=headers).status_code == 401
        assert (
            env.client.post(
                "/api/sessions/me/continue", headers={**ORIGIN, **headers}, json={"client_seq": 1}
            ).status_code
            == 401
        )
    env.client.cookies.set("cg_session", "forged-by-client", path="/api")
    assert env.client.get("/api/sessions/me").status_code == 401
    assert env.store.rows == {} and env.store.tokens == {}


def test_x_session_is_refused_in_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    _required_env(monkeypatch)
    monkeypatch.setenv("APP_ENV", "prod")
    settings = Settings(_env_file=None)
    app = create_app(settings)
    store = FakeStore()
    app.state.session_service = SessionService(store, settings, FrozenClock())
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, FrozenClock())
    with TestClient(app) as c:
        r = c.post("/api/sessions", headers=ORIGIN)
        token = re.search(r"cg_session=([^;]+)", r.headers["set-cookie"]).group(1)  # type: ignore[union-attr]
        c.cookies.clear()
        assert c.get("/api/sessions/me", headers={"X-Session": token}).status_code in (
            400,
            401,
            403,
        )
        assert token_from_cookie_only(c, token).status_code == 200


def token_from_cookie_only(c: TestClient, token: str) -> Any:
    return c.get("/api/sessions/me", cookies={"cg_session": token})


# ---------------------------------------------------------------- resume input


def test_resume_rejects_bad_and_unknown_codes_without_echo(env: Env) -> None:
    _, code = env.create()
    bad = env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": "ABC0I1"})
    assert bad.status_code == 422 and "ABC0I1" not in bad.text
    extra = env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": code, "x": 1})
    assert extra.status_code == 422
    unknown = "ZZZZZZ" if code != "ZZZZZZ" else "YYYYYY"
    r = env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": unknown})
    assert r.status_code == 404 and r.json()["error"]["code"] == "INVALID_CODE"
    assert unknown not in r.text
    spaced = f" {code[:3].lower()} {code[3:]} "
    assert (
        env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": spaced}).status_code
        == 200
    )
    # the code never goes in a URL: GET on the route does not exist
    assert env.client.get(f"/api/sessions/resume?code={code}").status_code in (404, 405)


def test_code_is_hashed_with_the_pepper(env: Env) -> None:
    assert codes.hash_code("pepper-a", "ABCDEF") != codes.hash_code("pepper-b", "ABCDEF")
    assert codes.hash_code("p", "ABCDEF") == codes.hash_code("p", "ABCDEF")
    assert len(codes.hash_code("p", "ABCDEF")) == 32


def test_collision_regenerates(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    _, first = env.create()
    seq = iter([first, first, "ZZZZZZ"])
    monkeypatch.setattr(codes, "generate_code", lambda: next(seq))
    token2, code2 = env.create()
    assert code2 == "ZZZZZZ" and token2


# ---------------------------------------------------------------- logs


def test_code_and_token_never_appear_in_logs_or_urls(
    env: Env, capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    r = env.client.post("/api/sessions", headers=ORIGIN)
    code = r.json()["resume_code"]
    token = re.search(r"cg_session=([^;]+)", r.headers["set-cookie"]).group(1)  # type: ignore[union-attr]
    env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": code})
    env.client.post("/api/sessions/resume", headers=ORIGIN, json={"code": "QQQQQQ"})
    env.client.get("/api/sessions/me", headers={"X-Session": token})
    env.client.delete("/api/sessions/me", headers={**ORIGIN, "X-Session": token})
    out = capfd.readouterr()
    logged = out.out + out.err + "\n".join(rec.getMessage() for rec in caplog.records)
    assert "request" in logged  # the access log did run
    for secret in (code, "QQQQQQ", token):
        assert secret not in logged
    for event in env.store.events:
        assert code not in json.dumps(event, default=str)
        assert set(event) <= {"session_id", "at", "kind", "from_state", "to_state", "reason"}


def test_continue_loses_the_race_and_gets_the_replay(env: Env) -> None:
    """Two taps with the same client_seq: the second `advance` updates 0 rows, so it re-reads
    and returns the replay, never a second fresh view."""
    token, _ = env.create()
    h = {**ORIGIN, "X-Session": token}
    real = env.store.advance

    async def lost(session_id: Any, now: Any, seq: int) -> bool:
        await real(session_id, now, seq)  # the other request wins first
        return False

    env.store.advance = lost  # type: ignore[method-assign]
    r = env.client.post("/api/sessions/me/continue", headers=h, json={"client_seq": 1})
    assert r.status_code == 200 and r.json()["replayed"] is True
    assert env.only_row().last_seq == 1


def test_session_responses_are_not_cached(env: Env) -> None:
    r = env.client.post("/api/sessions", headers=ORIGIN)
    assert r.headers["cache-control"] == "no-store"
    assert env.client.get("/api/sessions/me").headers["cache-control"] == "no-store"
