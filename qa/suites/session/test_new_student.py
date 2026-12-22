"""AC-06: shared phone, New student starts a clean session (FR-05)."""

from __future__ import annotations

import pytest

from harness import ORIGIN, Harness


@pytest.mark.ac("AC-06")
def test_new_student_revokes_the_token_and_clears_the_cookie(harness: Harness) -> None:
    r = harness.client.post("/api/sessions", headers=ORIGIN)
    assert r.status_code == 201
    assert harness.client.get("/api/sessions/me").status_code == 200
    d = harness.client.delete("/api/sessions/me", headers=ORIGIN)
    assert d.status_code == 204
    assert "cg_session=" in d.headers["set-cookie"] and "Max-Age=0" in d.headers["set-cookie"]
    assert harness.client.get("/api/sessions/me").status_code == 401


@pytest.mark.ac("AC-06")
def test_next_student_gets_a_clean_session_with_nothing_of_the_first(harness: Harness) -> None:
    first = harness.client.post("/api/sessions", headers=ORIGIN).json()
    harness.store.seed(harness.row.id, state="CONVERSATION", questions_used=7, last_seq=7)
    harness.client.delete("/api/sessions/me", headers=ORIGIN)
    second = harness.client.post("/api/sessions", headers=ORIGIN).json()
    assert second["resume_code"] != first["resume_code"]
    assert second["view"]["state"] == "NEW"
    assert second["view"]["progress"]["questions_used"] == 0
    assert second["view"]["last_seq"] == 0


@pytest.mark.ac("AC-06")
def test_new_student_is_idempotent_and_never_errors_without_a_session(harness: Harness) -> None:
    assert harness.client.delete("/api/sessions/me", headers=ORIGIN).status_code == 204
    harness.client.post("/api/sessions", headers=ORIGIN)
    assert harness.client.delete("/api/sessions/me", headers=ORIGIN).status_code == 204
    assert harness.client.delete("/api/sessions/me", headers=ORIGIN).status_code == 204
