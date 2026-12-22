"""The scripted persona AI (`AI_GATEWAY=fake`, YAA-186): the switch, and one persona end to end
through the HTTP routes (in-memory stores, like test_chat_routes)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.ai.persona_fake import PERSONAS, PersonaGateway, shipped_ideas
from app.config import Settings
from app.conversation.ai import ConversationAi
from app.conversation.controller import Controller
from app.conversation.service import ConversationService, InMemoryConversationStore
from app.conversation.slots import Catalogue
from app.main import create_app
from app.ratelimit import RateLimiter
from tests.conversation.rig import prompt
from tests.fakes import FakeRateStore, FakeStore, FrozenClock

ORIGIN = {"Origin": "https://localhost:3000"}
GOLDEN = Path(__file__).parent / "golden"


def _settings(env: pytest.MonkeyPatch, **kw: str) -> Settings:
    for k, v in kw.items():
        env.setenv(k, v)
    return Settings(_env_file=None)


# ---------------------------------------------------------------- the switch


def test_fake_is_refused_in_prod(env: pytest.MonkeyPatch) -> None:
    env.setenv("APP_ENV", "prod")
    env.setenv("AI_GATEWAY", "fake")
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)
    assert "AI_GATEWAY" in str(exc.value)
    with pytest.raises(ValidationError):  # and a prod default is prod: the switch can't slip in
        create_app(Settings(_env_file=None))


def test_fake_is_refused_when_app_env_is_unset(env: pytest.MonkeyPatch) -> None:
    env.setenv("AI_GATEWAY", "fake")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("app_env", ["dev", "test"])
def test_fake_installs_the_persona_gateway(env: pytest.MonkeyPatch, app_env: str) -> None:
    app = create_app(_settings(env, APP_ENV=app_env, AI_GATEWAY="fake"))
    assert isinstance(app.state.ai_gateway, PersonaGateway)


def test_default_is_the_real_gateway(env: pytest.MonkeyPatch) -> None:
    s = _settings(env, APP_ENV="test")
    assert s.ai_gateway == "real"
    assert create_app(s).state.ai_gateway is None  # built on first use, as before


def test_raised_session_limit_is_refused_in_prod(env: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValidationError):
        _settings(env, APP_ENV="prod", SESSION_CREATE_IP_LIMIT="1000")
    assert _settings(env, APP_ENV="test", SESSION_CREATE_IP_LIMIT="1000").session_create_ip_limit


def test_session_limit_is_applied_and_still_on(env: pytest.MonkeyPatch) -> None:
    s = _settings(env, APP_ENV="test", SESSION_CREATE_IP_LIMIT="3")
    limiter = RateLimiter(FakeRateStore(), s, FrozenClock())

    async def run() -> list[bool]:
        return [(await limiter.session_create("1.2.3.4")).allowed for _ in range(4)]

    assert asyncio.run(run()) == [True, True, True, False]


def test_shipped_ideas_equal_the_golden_files() -> None:
    expect: dict[str, list[str]] = {}
    for name in PERSONAS:
        idea = json.loads((GOLDEN / f"{name}.json").read_text())["input"]["profile"]["idea"]
        if idea:
            expect[idea["text"].lower()] = idea["matched_career_ids"]
    assert {k: v for k, v in shipped_ideas().items()} == {
        " ".join(k.split()): v for k, v in expect.items()
    }


# ---------------------------------------------------------------- one persona over HTTP


class Rig:
    def __init__(self, client: TestClient, token: str, store: InMemoryConversationStore) -> None:
        self.client, self.token, self.store, self.seq = client, token, store, 0

    def answer(self, **kw: Any) -> dict[str, Any]:
        self.seq += 1
        r = self.client.post(
            "/api/sessions/me/answers",
            headers={**ORIGIN, "X-Session": self.token},
            json={"client_seq": self.seq, **kw},
        )
        assert r.status_code == 200, r.text
        return r.json()  # type: ignore[no-any-return]


@pytest.fixture
def rig(env: pytest.MonkeyPatch) -> Iterator[Rig]:
    s = _settings(env, APP_ENV="test", COOKIE_SECURE="false", AI_GATEWAY="fake")
    app = create_app(s)
    clock, sessions = FrozenClock(), FakeStore()
    store = InMemoryConversationStore()
    gw = app.state.ai_gateway
    prompts = {"word": prompt("word"), "understand": prompt("understand")}
    ctl = Controller(Catalogue(), ConversationAi(gw, prompts), distress_terms=(), distress_copy={})
    from app.session.service import SessionService

    app.state.session_service = SessionService(sessions, s, clock)
    app.state.rate_limiter = RateLimiter(FakeRateStore(), s, clock)
    app.state.conversation_service = ConversationService(store, ctl, clock)
    with TestClient(app) as client:
        r = client.post("/api/sessions", headers=ORIGIN)
        token = r.cookies["cg_session"]
        client.cookies.clear()
        (sid,) = sessions.rows
        asyncio.run(app.state.conversation_service.start(sid, "R1"))
        yield Rig(client, token, store)


def _answers(profile: dict[str, Any]) -> dict[str, Any]:
    """The persona's golden profile as the chat answers a student would give, by slot."""
    edu, idea, con = profile["education"], profile["idea"], profile["constraints"]
    a: dict[str, Any] = {
        "education.group": edu["group"],
        "education.marks_band": edu["marks_band"],
        "worries": profile["worries"],
        "constraints.study_years": con["study_years"],
        "constraints.earn_soon": con["earn_soon"],
    }
    if idea:
        a["idea"] = f"I want to be a {idea['text']}"
        a["idea.source"], a["idea.confidence"] = idea["source"], str(idea["confidence"])
    else:
        a["idea"] = "not sure"
    return a


@pytest.mark.parametrize("persona", PERSONAS)
def test_persona_run_ends_in_the_golden_profile(rig: Rig, persona: str) -> None:
    prof = json.loads((GOLDEN / f"{persona}.json").read_text())["input"]["profile"]
    ans = _answers(prof)
    v = rig.answer(slot="stage", input="tap", value=prof["stage"])
    v = rig.answer(slot="clarity_before", input="skip")
    for _ in range(16):
        st = v["step"]
        if st["kind"] != "question":
            break
        assert v["mode"] == "ai"  # the fake worded every question: the session never went tap-only
        a = ans.get(st["slot"])
        if a is None:  # subjects and exams come from the KB (not loaded here): skipped
            v = rig.answer(slot=st["slot"], input="skip")
        elif st["slot"] == "idea":
            v = rig.answer(slot="idea", input="text", text=a)
        else:
            v = rig.answer(slot=st["slot"], input="tap", value=a)
    assert v["state"] == "CONFIRMATION" and v["step"]["kind"] == "confirmation"
    (row,) = rig.store.rows.values()
    got = row.state.profile()
    assert got["education.group"] == prof["education"]["group"]
    assert got["education.marks_band"] == prof["education"]["marks_band"]
    assert got["worries"] == prof["worries"]
    assert got["constraints.study_years"] == prof["constraints"]["study_years"]
    assert got["constraints.earn_soon"] == prof["constraints"]["earn_soon"]
    if prof["idea"]:
        assert got["idea.source"] == prof["idea"]["source"]
        assert got["idea.confidence"] == str(prof["idea"]["confidence"])
        assert prof["idea"]["text"].lower() in got["idea"]["text"].lower()
    else:
        assert got["idea"] == "not_sure"


# ---------------------------------------------------------------- what the fake answers


def _doc(slot: str, values: list[str], text: str, **kw: Any) -> dict[str, Any]:
    return {"job": "understand", "current_slot": slot, "slots": [{"slot": slot, "values": values}],
            "student_text": text, "kb_snippets": [], **kw}  # fmt: skip


def test_idea_text_gets_the_golden_career_ids() -> None:
    gw = PersonaGateway()
    free = ["<free_text>", "not_sure"]
    for persona, ids in (
        ("a YouTuber", ["CA_VIDEO_EDITOR", "CA_DIGITAL_MARKETER", "CA_JOURNALIST"]),
        ("a software engineer", ["CA_SOFTWARE_DEV"]),
    ):
        out = gw._understand(_doc("idea", free, f"I want to be {persona}"))
        assert out["kind"] == "answer" and out["suggested_career_ids"] == ids
    out = gw._understand(_doc("idea", ["<free_text>", "not_sure"], "astronaut"))
    assert out["kind"] == "answer" and out["suggested_career_ids"] == []


def test_other_free_text_on_a_button_slot() -> None:
    gw, vals = PersonaGateway(), ["maths_bio", "maths_cs", "arts", "other"]
    out = gw._understand(_doc("education.group", vals, "maths cs"))
    assert out["items"] == [{"slot": "education.group", "value": "maths_cs", "confidence": 0.9}]
    out = gw._understand(_doc("education.group", vals, "Diploma in hotel management"))
    assert out["items"][0]["value"] == "other"
    out = gw._understand(
        _doc("worries", ["marks", "competition", "other"], "marks and competition")
    )
    assert out["items"][0]["value"] == ["competition", "marks"]
    assert (
        gw._understand(_doc("idea.source", ["family", "friends"], "no idea"))["kind"] == "dont_know"
    )
    assert gw._understand(_doc("idea.source", ["family", "friends"], "hmm"))["kind"] == "unclear"


def test_student_question_is_answered_from_the_first_snippet() -> None:
    snip = {"id": "EX_NEET_UG", "type": "exam", "text": "NEET is the medical entrance. More here."}
    out = PersonaGateway()._understand(
        _doc("idea", ["<free_text>"], "What is NEET?", kb_snippets=[snip])
    )
    assert out["kind"] == "student_question" and out["kb_ids_used"] == ["EX_NEET_UG"]
    assert out["reply"] == "NEET is the medical entrance."


def test_word_is_one_short_question() -> None:
    from app.ai.persona_fake import _one_question

    assert _one_question("Do you have a career in mind? It's fine if not.") == (
        "Do you have a career in mind?"
    )
    long = " ".join(["word"] * 40) + "?"
    assert len(_one_question(long).split()) <= 25 and _one_question(long).endswith("?")
    assert _one_question("Tell me more.") == "Tell me more?"


def test_report_is_unscripted_and_falls_back() -> None:
    from app.ai import contracts as c

    gw = PersonaGateway()
    assert gw._reply(c.REPORT, _doc("x", [], "")) is None
