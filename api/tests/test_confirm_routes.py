"""POST /me/confirm over the in-memory stores: edits are tap-only and validated, one idea choice,
`done` moves to QUIZ and answers with the first quiz step. Postgres writes are CI's DB job."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest

from app.conversation.state import SlotState
from app.quiz.service import QuizService
from tests.fakes_quiz import FakeQuizStore
from tests.test_chat_routes import Env
from tests.test_chat_routes import env as _env  # noqa: F401  (the fixture)


@pytest.fixture
def cenv(_env: Env) -> Iterator[Env]:  # noqa: F811
    app: Any = _env.client.app
    svc = app.state.conversation_service
    app.state.quiz_service = QuizService(
        app.state.session_service, FakeQuizStore(_env.sessions), svc._clock
    )
    stored = asyncio.run(_env.store.load(_env.sid))
    st = stored.state
    st.state, st.stage = "CONFIRMATION", "studying_12th"
    st.slots["education.group"] = SlotState(status="filled", value="commerce", asked=True)
    st.slots["idea"] = SlotState(
        status="filled", value={"text": "a doctor", "matched_career_ids": []}, asked=True
    )
    st.idea_choices = [("c_doctor", "Doctor")]
    asyncio.run(_env.store.save(_env.sid, stored, seq=None, response=None))
    yield _env


def confirm(e: Env, **body: Any) -> Any:
    e.seq += 1
    r = e.post("confirm", {"client_seq": e.seq, **body})
    if r.status_code == 200:
        e.view = r.json()
    return r


def test_confirm_needs_a_session(cenv: Env) -> None:
    r = cenv.post("confirm", {"client_seq": 1}, token="nope")
    assert r.status_code == 401


def test_an_edit_changes_the_card_and_does_not_count(cenv: Env) -> None:
    before = asyncio.run(cenv.store.load(cenv.sid)).state.questions_used
    r = confirm(cenv, edits=[{"slot": "education.group", "value": "arts"}])
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["state"] == "CONFIRMATION" and body["step"]["kind"] == "confirmation"
    rows = {i["slot"]: i for i in body["step"]["summary"]}
    assert rows["education.group"]["value_label"] == "Arts"
    assert rows["idea"]["editable"] is False
    assert body["step"]["idea_choices"] == [{"value": "c_doctor", "label": "Doctor"}]
    assert body["progress"]["questions_used"] == before


def test_bad_edits_are_422_and_change_nothing(cenv: Env) -> None:
    for edit in (
        {"slot": "education.group", "value": "astrology"},
        {"slot": "idea", "value": "x"},
        {"slot": "nope", "value": "x"},
    ):
        r = confirm(cenv, edits=[{"slot": "education.group", "value": "arts"}, edit])
        assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
        cenv.seq -= 1  # a rejected request does not use its number
    state = asyncio.run(cenv.store.load(cenv.sid)).state
    assert state.slots["education.group"].value == "commerce" and not state.corrections


def test_idea_choice_must_be_offered(cenv: Env) -> None:
    r = confirm(cenv, idea_career_id="c_pilot")
    assert r.status_code == 422
    cenv.seq -= 1
    assert confirm(cenv, idea_career_id="c_doctor").status_code == 200
    st = asyncio.run(cenv.store.load(cenv.sid)).state
    assert st.idea_choice == "c_doctor" and st.state == "CONFIRMATION"


def test_done_moves_to_quiz_with_the_first_item_and_is_one_round(cenv: Env) -> None:
    r = confirm(cenv, idea_career_id="none", done=True)
    body = r.json()
    assert r.status_code == 200 and body["state"] == "QUIZ"
    assert body["step"]["kind"] == "quiz_item" and body["last_seq"] == cenv.seq
    st = asyncio.run(cenv.store.load(cenv.sid)).state
    assert st.profile_confirmed and st.idea_choice == "none"
    again = confirm(cenv, done=True)  # a second round is not allowed
    assert again.status_code == 409 and again.json()["error"]["code"] == "STATE_CONFLICT"


def test_replay_and_gap(cenv: Env) -> None:
    confirm(cenv, done=True)
    seq = cenv.seq
    r = cenv.post("confirm", {"client_seq": seq, "done": True})
    assert r.status_code == 200 and r.json()["replayed"] is True
    assert r.json()["step"]["kind"] == "quiz_item"
    gap = cenv.post("confirm", {"client_seq": seq + 5})
    assert gap.status_code == 409 and gap.json()["error"]["code"] == "SEQ_GAP"


def test_confirm_before_the_round_is_409(_env: Env) -> None:  # noqa: F811
    r = _env.post("confirm", {"client_seq": 1, "done": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CONFLICT"


def test_confirm_while_paused_is_409_session_paused(cenv: Env) -> None:
    stored = asyncio.run(cenv.store.load(cenv.sid))
    stored.state.paused_from, stored.state.state = "CONFIRMATION", "PAUSED_DISTRESS"
    stored.state.distress_level = "stress"
    asyncio.run(cenv.store.save(cenv.sid, stored, seq=None, response=None))
    r = confirm(cenv, done=True)
    assert r.status_code == 409 and r.json()["error"]["code"] == "SESSION_PAUSED"


def test_bad_body_does_not_echo(cenv: Env) -> None:
    r = cenv.post(
        "confirm", {"client_seq": 1, "edits": [{"slot": "a", "value": 1.5}], "x": "SECRET"}
    )
    assert r.status_code == 422 and "SECRET" not in r.text
