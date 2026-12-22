"""POST /me/answers, POST /me/distress/resume and GET /me during a pause, over the in-memory
stores (the CI job has no database). The Postgres store has its own test."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.ai.fake import FakeGateway
from app.config import Settings
from app.conversation.ai import ConversationAi
from app.conversation.controller import Controller
from app.conversation.service import ConversationService, InMemoryConversationStore
from app.conversation.slots import Catalogue
from app.main import create_app
from app.ratelimit import RateLimiter
from app.safety.distress import DistressTerm
from app.session.service import SessionService
from tests.conftest import REQUIRED
from tests.conversation.rig import prompt
from tests.fakes import FakeRateStore, FakeStore, FrozenClock

ORIGIN = {"Origin": "https://localhost:3000"}
TERMS = (DistressTerm("end my life", "self_harm"), DistressTerm("so stressed", "stress"))
COPY = {"self_harm": ("We are here.", "Tele-MANAS 14416"), "stress": ("Take a pause.", None)}


class Env:
    def __init__(self, client: TestClient, sessions: FakeStore, store: Any) -> None:
        self.client, self.sessions, self.store = client, sessions, store
        self.token = ""
        self.seq = 0
        self.view: dict[str, Any] = {}
        self.sid: Any = None

    def post(self, path: str, body: dict[str, Any], token: str | None = None) -> Any:
        return self.client.post(
            f"/api/sessions/me/{path}", headers={**ORIGIN, "X-Session": token or self.token},
            json=body,
        )  # fmt: skip

    def answer(self, **kw: Any) -> Any:
        self.seq += 1
        r = self.post("answers", {"client_seq": self.seq, **kw})
        if r.status_code == 200:
            self.view = r.json()
        return r

    def to_conversation(self) -> None:
        assert self.answer(slot="stage", input="tap", value="studying_12th").status_code == 200
        assert self.answer(slot="clarity_before", input="skip").status_code == 200


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    settings = Settings(_env_file=None)
    app = create_app(settings)
    sessions, clock = FakeStore(), FrozenClock()
    sessions_svc = SessionService(sessions, settings, clock)
    store = InMemoryConversationStore()
    fake = FakeGateway()
    ctl = Controller(
        Catalogue(), ConversationAi(fake, {"understand": prompt("understand")}),
        distress_terms=TERMS, distress_copy=COPY,
    )  # fmt: skip
    app.state.session_service = sessions_svc
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, clock)
    app.state.conversation_service = ConversationService(store, ctl, clock)
    with TestClient(app) as client:
        e = Env(client, sessions, store)
        r = client.post("/api/sessions", headers=ORIGIN)
        e.token = r.cookies["cg_session"]
        client.cookies.clear()
        (e.sid,) = sessions.rows
        asyncio.run(app.state.conversation_service.start(e.sid, "R1"))
        yield e


def test_answers_need_a_session(env: Env) -> None:
    r = env.client.post(
        "/api/sessions/me/answers", headers=ORIGIN,
        json={"client_seq": 1, "slot": "stage", "input": "tap", "value": "studying_12th"},
    )  # fmt: skip
    assert r.status_code == 401
    r = env.post("answers", {"client_seq": 1, "slot": "stage", "input": "skip"}, token="nope")
    assert r.status_code == 401


def test_stage_then_clarity_then_first_question(env: Env) -> None:
    r = env.answer(slot="stage", input="tap", value="studying_12th")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert r.json()["state"] == "CLARITY_BEFORE" and r.json()["step"]["kind"] == "clarity"
    r = env.answer(slot="clarity_before", input="tap", value=4)
    body = r.json()
    assert body["state"] == "CONVERSATION" and body["step"]["kind"] == "question"
    assert body["last_seq"] == 2 and body["progress"]["questions_used"] >= 2


def test_replay_returns_the_stored_view_and_a_jump_is_a_gap(env: Env) -> None:
    first = env.answer(slot="stage", input="tap", value="studying_12th").json()
    again = env.post(
        "answers", {"client_seq": 1, "slot": "stage", "input": "tap", "value": "studying_12th"}
    ).json()
    assert again["replayed"] is True and again["step"] == first["step"]
    gap = env.post("answers", {"client_seq": 5, "slot": "clarity_before", "input": "skip"})
    assert gap.status_code == 409 and gap.json()["error"]["code"] == "SEQ_GAP"
    assert gap.json()["error"]["details"]["expected_seq"] == 2


def test_wrong_slot_is_409_with_the_current_view(env: Env) -> None:
    env.to_conversation()
    r = env.answer(slot="not.the.current.one", input="tap", value="x")
    err = r.json()["error"]
    assert r.status_code == 409 and err["code"] == "STATE_CONFLICT"
    assert err["details"]["view"]["step"]["kind"] == "question"


def test_bad_body_is_a_422_that_does_not_echo(env: Env) -> None:
    r = env.post("answers", {"client_seq": 0, "slot": "stage", "input": "shout", "x": "SECRET"})
    assert r.status_code == 422 and "SECRET" not in r.text


def test_text_over_500_is_422_text_too_long_and_not_echoed(env: Env) -> None:
    env.to_conversation()
    slot = env.view
    long = "a long answer " * 60
    r = env.answer(slot=slot["step"]["slot"], input="text", text=long)
    assert r.status_code == 422 and r.json()["error"]["code"] == "TEXT_TOO_LONG"
    assert "a long answer" not in r.text


def _paused(env: Env, text: str) -> Any:
    env.to_conversation()
    r = env.answer(slot=env.view["step"]["slot"], input="text", text=text)
    env.sessions.seed(env.sid, state=r.json()["state"])
    return r


def test_typed_distress_pauses_and_blocks_answers(env: Env) -> None:
    r = _paused(env, "I want to end my life")
    body = r.json()
    assert r.status_code == 200 and body["state"] == "PAUSED_DISTRESS"
    assert body["step"]["kind"] == "distress" and body["step"]["distress"]["level"] == "self_harm"
    blocked = env.answer(slot="x", input="skip")
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "SESSION_PAUSED"
    (flag,) = env.store.distress_flags
    assert flag.level == "self_harm" and flag.source == "word_list"


def test_stress_pause_continue_returns_to_the_same_question(env: Env) -> None:
    r = _paused(env, "I am so stressed")
    assert r.json()["step"]["distress"]["choices"] == ["continue", "later"]
    env.seq += 1
    back = env.post("distress/resume", {"choice": "continue", "client_seq": env.seq})
    assert back.status_code == 200 and back.json()["state"] == "CONVERSATION"


def test_self_harm_continue_needs_a_fresh_get_first(env: Env) -> None:
    _paused(env, "I want to end my life")
    env.seq += 1
    early = env.post("distress/resume", {"choice": "continue", "client_seq": env.seq})
    assert early.status_code == 409 and early.json()["error"]["code"] == "STATE_CONFLICT"
    me = env.client.get("/api/sessions/me", headers={"X-Session": env.token}).json()
    assert me["step"]["kind"] == "welcome_back"
    assert me["step"]["distress"]["choices"] == ["continue", "start_fresh", "later"]
    ok = env.post("distress/resume", {"choice": "continue", "client_seq": env.seq})
    assert ok.status_code == 200 and ok.json()["state"] == "CONVERSATION"


def test_later_acknowledges_and_stays_paused(env: Env) -> None:
    _paused(env, "I am so stressed")
    env.seq += 1
    r = env.post("distress/resume", {"choice": "later", "client_seq": env.seq})
    assert r.status_code == 200 and r.json()["state"] == "PAUSED_DISTRESS"


def test_start_fresh_makes_a_new_session_and_revokes_the_old_token(env: Env) -> None:
    _paused(env, "I want to end my life")
    env.client.get("/api/sessions/me", headers={"X-Session": env.token})  # arms it
    env.seq += 1
    r = env.post("distress/resume", {"choice": "start_fresh", "client_seq": env.seq})
    assert r.status_code == 200 and r.json()["state"] == "NEW"
    new_token = r.cookies["cg_session"]
    env.client.cookies.clear()
    assert new_token != env.token and len(env.sessions.rows) == 2
    old = env.client.get("/api/sessions/me", headers={"X-Session": env.token})
    assert old.status_code == 401


def test_resume_outside_a_pause_is_a_conflict(env: Env) -> None:
    r = env.post("distress/resume", {"choice": "continue", "client_seq": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CONFLICT"


def test_continue_on_a_new_session_hands_back_the_stage_question(env: Env) -> None:
    """YAA-189: POST /continue starts the conversation, so /answers is reachable."""
    r = env.post("continue", {"client_seq": 1})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["state"] == "NEW" and body["last_seq"] == 1
    step = body["step"]
    assert step["kind"] == "question" and step["slot"] == "stage" and step["options"]
    again = env.post("continue", {"client_seq": 1}).json()
    assert again["replayed"] is True and again["step"]["slot"] == "stage"
