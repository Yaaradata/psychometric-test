"""Quiz routes: order, tie-breakers, reality check, replay by client_seq (ADR-0012)."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.quiz.content import OPTION_CODES, QUIZ_VERSION, load_content
from app.quiz.flow import RcQuestion
from app.quiz.service import QuizService
from app.ratelimit import RateLimiter
from app.session import codes
from app.session.service import SessionService
from tests.conftest import REQUIRED
from tests.fakes import FakeRateStore, FakeStore, FrozenClock
from tests.fakes_quiz import FakeQuizStore

ORIGIN = {"Origin": "https://localhost:3000"}
PERSONAS = json.loads((Path(__file__).parent / "fixtures/prototype_quiz_personas.json").read_text())
CONTENT = load_content()
SIX = [RcQuestion(f"DD_DOCTOR_{n}", f"Question {n}?") for n in range(1, 7)]


class Ranker:
    def __init__(self, career: str | None) -> None:
        self.career = career

    async def top_career(self, answers: Any, order: Sequence[str]) -> str | None:
        return self.career


class Env:
    def __init__(self, client: TestClient, sessions: FakeStore, quiz: FakeQuizStore) -> None:
        self.client, self.sessions, self.quiz = client, sessions, quiz
        self.token = ""
        self.seq = 0

    def start(self, state: str = "QUIZ", questions_used: int = 5) -> None:
        r = self.client.post("/api/sessions", headers=ORIGIN)
        self.token = r.cookies["cg_session"]
        (sid,) = self.sessions.rows
        self.sid = sid
        self.sessions.seed(sid, state=state, questions_used=questions_used)
        self.client.cookies.clear()

    def post(self, answers: list[dict[str, Any]], token: str | None = None) -> Any:
        return self.client.post(
            "/api/sessions/me/quiz", headers={**ORIGIN, "X-Session": token or self.token},
            json={"answers": answers},
        )  # fmt: skip

    def answer(self, item_id: str, value: str, seq: int | None = None) -> dict[str, Any]:
        self.seq = seq or self.seq + 1
        return {"client_seq": self.seq, "item_id": item_id, "value": value}

    def persona_batch(self, key: str) -> list[dict[str, Any]]:
        answers = PERSONAS[key]["answers"]
        return [self.answer(it.item_id, OPTION_CODES[answers[it.item_id]]) for it in CONTENT.items]


def make(monkeypatch: pytest.MonkeyPatch, ranker: Ranker | None = None) -> Iterator[Env]:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    settings = Settings(_env_file=None)
    app = create_app(settings)
    sessions, clock = FakeStore(), FrozenClock()
    svc = SessionService(sessions, settings, clock)
    quiz = FakeQuizStore(sessions)
    quiz.sets["CA_DOCTOR"] = SIX
    app.state.session_service = svc
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, clock)
    app.state.quiz_service = QuizService(svc, quiz, clock, ranker)
    with TestClient(app) as client:
        yield Env(client, sessions, quiz)


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    yield from make(monkeypatch)


@pytest.fixture
def env_ranked(monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    yield from make(monkeypatch, Ranker("CA_DOCTOR"))


# ---------------------------------------------------------------- GET /api/quiz
def test_get_quiz_serves_30_items_in_display_order_and_is_cacheable(env: Env) -> None:
    r = env.client.get("/api/quiz")
    assert r.status_code == 200
    body = r.json()
    assert body["quiz_version"] == QUIZ_VERSION
    assert [i["item_id"] for i in body["items"]] == [i.item_id for i in CONTENT.items]
    assert body["items"][0]["options"][0] == {"value": "love", "label": "Love it"}
    assert r.headers["etag"] == f'W/"quiz@{QUIZ_VERSION}"'
    assert r.headers["cache-control"] == "public, max-age=86400"
    again = env.client.get("/api/quiz", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304


# ---------------------------------------------------------------- the flow
def test_first_item_and_progress(env: Env) -> None:
    env.start()
    first = CONTENT.items[0]
    r = env.post([env.answer(first.item_id, "love")])
    assert r.status_code == 200
    v = r.json()
    assert v["state"] == "QUIZ" and v["last_seq"] == 1
    assert v["step"]["kind"] == "quiz_item" and v["step"]["item_id"] == CONTENT.items[1].item_id
    assert v["progress"]["quiz_done"] == 1 and v["progress"]["quiz_total"] == 30


def test_continue_mid_quiz_hands_back_the_next_quiz_item(env: Env) -> None:
    env.start()
    env.post([env.answer(CONTENT.items[0].item_id, "love")])
    r = env.client.post(
        "/api/sessions/me/continue", headers={**ORIGIN, "X-Session": env.token},
        json={"client_seq": 2},
    )  # fmt: skip
    assert r.status_code == 200
    v = r.json()
    assert v["state"] == "QUIZ" and v["last_seq"] == 2
    assert v["step"]["kind"] == "quiz_item" and v["step"]["item_id"] == CONTENT.items[1].item_id
    assert v["progress"]["quiz_done"] == 1


def test_ac31_close_top_two_gives_one_tie_breaker_then_ac33_idea_reality_check(env: Env) -> None:
    env.start()
    env.quiz.ideas[env.sid] = "CA_DOCTOR"
    v = env.post(env.persona_batch("divya")).json()
    assert v["state"] == "TIE_BREAK"
    assert v["step"]["kind"] == "tie_breaker" and v["step"]["item_id"] == "TB-HLT-PPL"
    assert [o["value"] for o in v["step"]["options"]] == ["a", "b"]
    assert v["step"]["options"][0]["label"] == CONTENT.tie_statements["HLT"]
    assert env.sessions.rows[env.sid].state == "TIE_BREAK"
    assert env.sid not in env.quiz.scores  # scores are written when the interest stage ends

    v = env.post([env.answer("TB-HLT-PPL", "a")]).json()
    assert v["state"] == "REALITY_CHECK"
    assert v["step"]["kind"] == "reality_check" and v["step"]["career_id"] == "CA_DOCTOR"
    taps = 0
    for q in SIX:
        assert v["step"]["item_id"] == q.question_id
        v = env.post([env.answer(q.question_id, "yes")]).json()
        taps += 1
    assert taps <= 6
    assert v["state"] == "BUILDING" and v["step"]["kind"] == "building"
    assert v["progress"]["questions_used"] == 5  # the reality check does not use the 12 questions

    rows = env.quiz.scores[env.sid]
    assert sorted(r.rank for r in rows) == list(range(1, 11))
    by = {r.area: r for r in rows}
    assert by["HLT"].rank == 1 and by["HLT"].score == 100 and by["HLT"].band == "high"
    assert by["PPL"].rank == 2 and by["PPL"].tie_break == "normal"
    assert by["CRT"].worth_exploring is False or by["CRT"].score == 0


def test_ac31_wide_gap_has_no_tie_breaker_and_skips_without_a_career(env: Env) -> None:
    env.start()
    batch = env.persona_batch("divya")
    # make the top two 100 / 25: PPL Love+Okay -> Not for me x2
    for a in batch:
        if a["item_id"].startswith("ACT-PPL"):
            a["value"] = "not_for_me"
    v = env.post(batch).json()
    assert v["state"] == "BUILDING"  # no tie-breaker, no idea, no ranker: reality check skipped
    assert sorted(r.rank for r in env.quiz.scores[env.sid]) == list(range(1, 11))


def test_ac32_flat_interests_ask_three_knockout_tie_breakers(env: Env) -> None:
    env.start()
    batch = env.persona_batch("divya")
    for a in batch:
        if a["item_id"].startswith("ACT-"):
            a["value"] = "okay"
    v = env.post(batch).json()
    assert v["step"]["kind"] == "tie_breaker"
    seen = []
    while v["state"] == "TIE_BREAK":
        seen.append(v["step"]["item_id"])
        v = env.post([env.answer(v["step"]["item_id"], "a")]).json()
    assert len(seen) == 3
    assert seen[2] == f"TB-{seen[0].split('-')[1]}-{seen[1].split('-')[1]}"
    rows = env.quiz.scores[env.sid]
    assert {r.tie_break for r in rows if r.tie_break} == {"knockout"}
    assert next(r for r in rows if r.rank == 1).area == seen[0].split("-")[1]


def test_ac33_top_career_without_a_set_skips_the_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env in make(monkeypatch, Ranker("CA_NO_SET")):
        env.start()
        v = env.post(env.persona_batch("divya")).json()
        v = env.post([env.answer("TB-HLT-PPL", "b")]).json()
        assert v["state"] == "BUILDING"


def test_top_ranked_career_set_is_used_when_there_is_no_idea(env_ranked: Env) -> None:
    env = env_ranked
    env.start()
    env.post(env.persona_batch("divya"))
    v = env.post([env.answer("TB-HLT-PPL", "a")]).json()
    assert v["step"]["kind"] == "reality_check" and v["step"]["career_id"] == "CA_DOCTOR"


# ---------------------------------------------------------------- idempotency (ADR-0012)
def test_replaying_the_same_client_seq_saves_once(env: Env) -> None:
    env.start()
    batch = env.persona_batch("divya")[:5]
    first = env.post(batch).json()
    assert first.get("replayed") is None and env.quiz.saves == 5
    again = env.post(batch).json()
    assert again["replayed"] is True and env.quiz.saves == 5
    assert again["step"] == first["step"] and again["last_seq"] == 5
    assert len(env.quiz.rows[env.sid]) == 5


def test_a_batch_with_old_and_new_numbers_applies_only_the_new(env: Env) -> None:
    env.start()
    batch = env.persona_batch("divya")
    env.post(batch[:3])
    v = env.post(batch[1:6]).json()
    assert env.quiz.saves == 6 and v["last_seq"] == 6 and "replayed" not in v


def test_batch_is_applied_in_client_seq_order(env: Env) -> None:
    env.start()
    batch = env.persona_batch("divya")[:3]
    v = env.post(list(reversed(batch))).json()
    assert v["last_seq"] == 3 and v["progress"]["quiz_done"] == 3


def test_a_gap_is_refused_with_the_expected_number(env: Env) -> None:
    env.start()
    r = env.post([env.answer(CONTENT.items[0].item_id, "love", seq=3)])
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "SEQ_GAP"
    assert r.json()["error"]["details"] == {"expected_seq": 1}
    assert env.quiz.saves == 0


def test_wrong_item_after_a_good_one_returns_view_with_the_saved_answer(env: Env) -> None:
    env.start()
    first = env.answer(CONTENT.items[0].item_id, "love")
    r = env.post([first, env.answer(CONTENT.items[5].item_id, "love")])
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CONFLICT"
    view = r.json()["error"]["details"]["view"]
    assert view["last_seq"] == 1 and view["progress"]["quiz_done"] == 1


def test_duplicate_numbers_inside_one_batch_are_refused(env: Env) -> None:
    env.start()
    a = env.answer(CONTENT.items[0].item_id, "love", seq=1)
    assert env.post([a, a]).status_code == 422


# ---------------------------------------------------------------- refusals
def test_answer_for_the_wrong_item_is_a_state_conflict(env: Env) -> None:
    env.start()
    r = env.post([env.answer(CONTENT.items[5].item_id, "love")])
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CONFLICT"
    assert env.quiz.saves == 0
    assert r.json()["error"]["details"]["view"]["state"] == "QUIZ"


@pytest.mark.parametrize("value", ["strong", "a", "yes", "love "])
def test_a_value_that_does_not_fit_the_item_is_422(env: Env, value: str) -> None:
    env.start()
    r = env.post([env.answer(CONTENT.items[0].item_id, value)])
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert f'"{value}"' not in json.dumps(r.json())


def test_strength_items_take_strength_values_only(env: Env) -> None:
    env.start()
    env.post(env.persona_batch("divya")[:20])
    item = CONTENT.items[20].item_id
    assert env.post([env.answer(item, "love", seq=21)]).status_code == 422
    assert env.post([env.answer(item, "strong", seq=21)]).status_code == 200


@pytest.mark.parametrize("state", ["NEW", "STAGE", "CONFIRMATION", "BUILDING", "REPORT"])
def test_wrong_state_is_a_state_conflict_with_the_view(env: Env, state: str) -> None:
    env.start(state=state)
    r = env.post([env.answer(CONTENT.items[0].item_id, "love")])
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "STATE_CONFLICT"
    assert r.json()["error"]["details"]["view"]["state"] == state


def test_distress_pause_blocks_answers(env: Env) -> None:
    env.start(state="PAUSED_DISTRESS")
    env.sessions.seed(env.sid, distress_level="stress")
    r = env.post([env.answer(CONTENT.items[0].item_id, "love")])
    assert r.status_code == 409 and r.json()["error"]["code"] == "SESSION_PAUSED"


def test_unknown_token_is_401_and_body_is_validated(env: Env) -> None:
    env.start()
    assert env.post([env.answer(CONTENT.items[0].item_id, "love")], token="nope").status_code == 401
    r = env.client.post(
        "/api/sessions/me/quiz", headers={**ORIGIN, "X-Session": env.token},
        json={"answers": [{"client_seq": 0, "item_id": "x", "value": "love"}]},
    )  # fmt: skip
    assert r.status_code == 422
    extra = env.client.post(
        "/api/sessions/me/quiz", headers={**ORIGIN, "X-Session": env.token},
        json={"answers": [{"client_seq": 1, "item_id": "x", "value": "love", "name": "A"}]},
    )  # fmt: skip
    assert extra.status_code == 422
    assert codes.generate_code() not in extra.text
