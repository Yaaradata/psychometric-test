"""AC-01: anonymous session + 6-character code, no personal field (FR-01, FR-04)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from harness import ORIGIN, Harness

ALPHABET = set("ABCDEFGHJKMNPQRSTUVWXYZ23456789")  # no I, L, O, 0, 1


@pytest.mark.ac("AC-01")
def test_create_returns_a_six_character_code_once(harness: Harness) -> None:
    r = harness.client.post("/api/sessions", headers=ORIGIN)
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"resume_code", "expires_at", "view"}
    code = body["resume_code"]
    assert len(code) == 6 and set(code) <= ALPHABET
    assert body["view"]["state"] == "NEW"
    # the code is never shown again: not in /me, not in the cookie
    again = harness.client.get("/api/sessions/me")
    assert code not in again.text
    assert code not in r.headers["set-cookie"]


@pytest.mark.ac("AC-01")
def test_codes_are_unique_and_in_the_alphabet_over_many_sessions(harness: Harness) -> None:
    seen = set()
    for n in range(40):
        if n % 20 == 0:  # one IP: stay under the 30 per hour create limit (YAA-62)
            harness.clock.advance(timedelta(hours=1))
        _, code = harness.start()
        assert len(code) == 6 and set(code) <= ALPHABET
        seen.add(code)
    assert len(seen) == 40


@pytest.mark.ac("AC-01")
def test_no_personal_field_is_accepted_or_stored(harness: Harness) -> None:
    r = harness.client.post(
        "/api/sessions",
        headers=ORIGIN,
        json={"name": "Priya", "phone": "9876543210", "email": "p@example.com"},
    )
    assert r.status_code == 201
    stored = repr(harness.row)
    for value in ("Priya", "9876543210", "p@example.com"):
        assert value not in stored
        assert value not in r.text


@pytest.mark.ac("AC-01")
def test_session_cookie_is_http_only_and_not_readable_by_scripts(harness: Harness) -> None:
    r = harness.client.post("/api/sessions", headers=ORIGIN)
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert "Path=/api" in cookie
