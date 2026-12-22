"""AC-02 resume within 7 days (same browser or by code); AC-03 expiry after 7 days + 1 minute."""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from harness import Harness


def _answered_five(h: Harness) -> None:
    h.store.seed(h.row.id, state="CONVERSATION", questions_used=5, last_seq=5, current_slot="s")


@pytest.mark.ac("AC-02")
def test_same_browser_gets_welcome_back_with_progress_kept(harness: Harness) -> None:
    token, _ = harness.start()
    _answered_five(harness)
    harness.clock.advance(timedelta(days=3))
    view = harness.me(token).json()
    assert view["step"]["kind"] == "welcome_back"
    assert view["progress"]["questions_used"] == 5


@pytest.mark.ac("AC-02")
def test_other_browser_resumes_by_code_lower_case_and_old_token_stops_working(
    harness: Harness,
) -> None:
    token, code = harness.start()
    _answered_five(harness)
    harness.clock.advance(timedelta(days=6, hours=23))
    other = TestClient(harness.client.app)
    r = harness.resume(code.lower(), other)
    assert r.status_code == 200
    assert r.json()["step"]["kind"] == "welcome_back"
    assert r.json()["progress"]["questions_used"] == 5
    assert harness.me(token).status_code == 401


@pytest.mark.ac("AC-02")
def test_resume_never_continues_by_itself(harness: Harness) -> None:
    token, code = harness.start()
    _answered_five(harness)
    harness.resume(code)
    assert harness.row.last_seq == 5  # only Continue moves the sequence


@pytest.mark.ac("AC-03")
def test_session_open_until_7_days_then_gone_after_one_more_minute(harness: Harness) -> None:
    token, code = harness.start()
    harness.clock.advance(timedelta(days=7))
    assert harness.me(token).status_code == 200  # exactly 7 days: still open
    harness.clock.advance(timedelta(minutes=1))
    assert harness.me(token).status_code == 410


@pytest.mark.ac("AC-03")
def test_expired_code_is_refused_and_session_marked_expired(harness: Harness) -> None:
    _, code = harness.start()
    harness.clock.advance(timedelta(days=7, minutes=1))
    r = harness.resume(code)
    assert r.status_code == 410
    assert r.json()["error"]["code"] == "SESSION_EXPIRED"
    assert r.json()["error"]["details"] == {"action": "start_fresh"}
    assert harness.row.state == "EXPIRED"


@pytest.mark.ac("AC-03")
def test_expiry_slides_from_the_last_tap_not_from_creation(harness: Harness) -> None:
    token, _ = harness.start()
    harness.clock.advance(timedelta(days=5))
    assert harness.cont(token, 1).status_code == 200
    harness.clock.advance(timedelta(days=5))  # 10 days since creation, 5 since the tap
    assert harness.me(token).status_code == 200


@pytest.mark.ac("AC-03")
def test_expired_student_can_start_fresh_with_a_new_code(harness: Harness) -> None:
    _, old = harness.start()
    harness.clock.advance(timedelta(days=8))
    assert harness.resume(old).status_code == 410
    token, new = harness.start()
    assert new != old and harness.me(token).status_code == 200
