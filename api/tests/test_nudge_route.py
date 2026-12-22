"""POST /me/nudge (FR-49): from the report, the unknown stage slots come back as tap-only steps;
after the last one the state is BUILDING. In-memory stores, no database."""

from __future__ import annotations

import asyncio
from typing import Any

from app.conversation.slots import UNKNOWN, Catalogue
from app.conversation.state import SlotState
from tests.test_chat_routes import Env, env  # noqa: F401  (the fixture)


def _to_report(e: Env, unknown: int = 4, state: str = "REPORT") -> list[str]:
    """Put the session on the report with `unknown` optional stage slots unknown."""
    stored = asyncio.run(e.store.load(e.sid))
    st = stored.state
    st.stage = "studying_12th"
    st.state, st.current_slot = state, None
    optional = [
        s.code
        for s in Catalogue().applicable(st.stage)
        if s.optional and not s.needs_idea and s.input != "text"
    ]
    chosen = optional[:unknown]
    assert len(chosen) == unknown
    for s in Catalogue().applicable(st.stage):
        st.slots[s.code] = SlotState(status="filled", value="x", asked=True)
    for code in chosen:
        st.slots[code] = SlotState(status="unknown", value=UNKNOWN, asked=True)
    st.unknown_slots = list(chosen)
    asyncio.run(e.store.save(e.sid, stored, seq=None, response=None))
    return chosen


def test_nudge_needs_a_session(env: Env) -> None:  # noqa: F811
    r = env.client.post("/api/sessions/me/nudge", headers={"Origin": "https://localhost:3000"})
    assert r.status_code == 401


def test_nudge_reopens_unknown_slots_as_tap_steps(env: Env) -> None:  # noqa: F811
    chosen = _to_report(env)
    r = env.post("nudge", {})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body: Any = r.json()
    assert body["state"] == "CONVERSATION" and body["step"]["kind"] == "question"
    assert body["step"]["slot"] == chosen[0]
    assert body["step"]["allow_text"] is False and body["step"]["wording_source"] == "standard"
    assert body["last_seq"] == 0  # no client_seq on the nudge itself
    again = env.post("nudge", {}).json()  # asking twice does not reopen or skip anything
    assert again["step"]["slot"] == chosen[0]


def test_nudge_answers_end_in_building_and_clear_unknowns(env: Env) -> None:  # noqa: F811
    chosen = _to_report(env)
    view = env.post("nudge", {}).json()
    for code in chosen:
        assert view["step"]["slot"] == code
        opt = next(o["value"] for o in view["step"]["options"] if o["value"] != "not_sure")
        multi = view["step"].get("multi")
        r = env.answer(slot=code, input="tap", value=[opt] if multi else opt)
        assert r.status_code == 200, r.text
        view = r.json()
    assert view["state"] == "BUILDING" and view["step"]["kind"] == "building"
    st = asyncio.run(env.store.load(env.sid)).state
    assert st.unknown_slots == [] and st.nudging is False
    assert all(st.slots[c].status == "filled" for c in chosen)
    assert env.answer(slot=chosen[0], input="tap", value="x").status_code == 409


def test_not_sure_keeps_the_slot_unknown(env: Env) -> None:  # noqa: F811
    chosen = _to_report(env)
    view = env.post("nudge", {}).json()
    assert any(o["value"] == "not_sure" for o in view["step"]["options"])
    r = env.answer(slot=chosen[0], input="skip")
    assert r.status_code == 200
    st = asyncio.run(env.store.load(env.sid)).state
    assert st.unknown_slots == [chosen[0]]


def test_nudge_is_only_for_a_report_with_four_unknowns(env: Env) -> None:  # noqa: F811
    r = env.post("nudge", {})  # a brand new session
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CONFLICT"
    _to_report(env, unknown=3)
    assert env.post("nudge", {}).status_code == 409


def test_nudge_in_a_distress_pause_is_session_paused(env: Env) -> None:  # noqa: F811
    _to_report(env)
    stored = asyncio.run(env.store.load(env.sid))
    stored.state.paused_from, stored.state.state = "REPORT", "PAUSED_DISTRESS"
    stored.state.distress_level = "stress"
    asyncio.run(env.store.save(env.sid, stored, seq=None, response=None))
    r = env.post("nudge", {})
    assert r.status_code == 409 and r.json()["error"]["code"] == "SESSION_PAUSED"
