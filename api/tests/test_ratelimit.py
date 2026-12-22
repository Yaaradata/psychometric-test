"""Rate limiter (YAA-62): AC-04, session creation 30/IP/h, admin login 5/15 min, no raw IPs,
exact counting under parallel requests, global wrong-code counter, route-level wiring (S1, D5).
Frozen clock throughout."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.ratelimit import RESUME_IP, RateLimiter, keys
from app.session.service import SessionService
from tests.conftest import REQUIRED
from tests.fakes import FakeRateStore, FakeStore, FrozenClock

ORIGIN = {"Origin": "https://localhost:3000"}
IP_A, IP_B = "203.0.113.7", "198.51.100.9"
WRONG = {"code": "ZZZZZZ"}


def _settings(monkeypatch: pytest.MonkeyPatch, **extra: str) -> Settings:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    for k, v in extra.items():
        monkeypatch.setenv(k, v)
    return Settings(_env_file=None)


class Rig:
    def __init__(self, settings: Settings) -> None:
        self.clock = FrozenClock()
        self.rstore = FakeRateStore()
        self.store = FakeStore()
        self.limiter = RateLimiter(self.rstore, settings, self.clock)
        self.app = create_app(settings)
        self.app.state.session_service = SessionService(self.store, settings, self.clock)
        self.app.state.rate_limiter = self.limiter

    def client(self, ip: str) -> TestClient:
        return TestClient(self.app, client=(ip, 50000))


@pytest.fixture
def rig(monkeypatch: pytest.MonkeyPatch) -> Iterator[Rig]:
    yield Rig(_settings(monkeypatch))


def resume(c: TestClient, code: str = "ZZZZZZ"):  # type: ignore[no-untyped-def]
    return c.post("/api/sessions/resume", headers=ORIGIN, json={"code": code})


# ------------------------------------------------------------------ AC-04 at the route


def test_resume_6th_try_after_5_wrong_codes_is_locked_for_15_min_then_allowed(rig: Rig) -> None:
    with rig.client(IP_A) as c:
        real = c.post("/api/sessions", headers=ORIGIN).json()["resume_code"]
        for _ in range(5):
            assert resume(c).status_code == 404
        locked = resume(c)
        assert locked.status_code == 429
        assert locked.json()["error"]["code"] == "RESUME_LOCKED"
        assert int(locked.headers["Retry-After"]) == 15 * 60
        # Even the RIGHT code is refused while locked: the check runs before the lookup.
        assert resume(c, real).status_code == 429
        rig.clock.advance(timedelta(minutes=14, seconds=59))
        assert resume(c, real).status_code == 429
        rig.clock.advance(timedelta(seconds=2))
        assert resume(c, real).status_code == 200


def test_resume_counts_bad_format_and_bad_body_as_wrong_tries(rig: Rig) -> None:
    with rig.client(IP_A) as c:
        assert resume(c, "ABC0I1").status_code == 422  # bad format
        assert c.post("/api/sessions/resume", headers=ORIGIN, json={"nope": 1}).status_code == 422
        for _ in range(3):
            assert resume(c).status_code == 404
        assert resume(c).status_code == 429


def test_resume_right_code_does_not_use_up_a_try(rig: Rig) -> None:
    with rig.client(IP_A) as c:
        real = c.post("/api/sessions", headers=ORIGIN).json()["resume_code"]
        for _ in range(4):
            assert resume(c).status_code == 404
        for _ in range(10):
            assert resume(c, real).status_code == 200
        assert resume(c).status_code == 404  # the 5th wrong
        assert resume(c).status_code == 429


def test_resume_lock_is_per_ip_and_spoofed_xff_does_not_move_it(rig: Rig) -> None:
    with rig.client(IP_A) as a, rig.client(IP_B) as b:
        for _ in range(5):
            resume(a)
        assert resume(a).status_code == 429
        assert resume(b).status_code == 404  # two clients do not share a lockout
        spoof = a.post(
            "/api/sessions/resume",
            headers={**ORIGIN, "X-Forwarded-For": "192.0.2.77"},
            json=WRONG,
        )
        assert spoof.status_code == 429  # socket peer is not a trusted proxy: header ignored


def test_resume_expired_session_with_right_code_is_not_a_wrong_try(rig: Rig) -> None:
    with rig.client(IP_A) as c:
        real = c.post("/api/sessions", headers=ORIGIN).json()["resume_code"]
        rig.clock.advance(timedelta(days=8))
        for _ in range(8):
            assert resume(c, real).status_code == 410


# ------------------------------------------------------------------ global counter (C13)


def test_global_wrong_code_counter_writes_one_security_event_per_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rig = Rig(_settings(monkeypatch, RESUME_GLOBAL_ALERT_THRESHOLD="6"))
    ips = [f"203.0.113.{n}" for n in range(1, 8)]
    for ip in ips[:5]:  # 5 different IPs, 1 wrong each: below the threshold
        with rig.client(ip) as c:
            resume(c)
    assert rig.rstore.events == []
    with rig.client(ips[5]) as c:
        resume(c)
    with rig.client(ips[6]) as c:
        resume(c)
    (event,) = rig.rstore.events
    assert event["kind"] == "resume_bruteforce_suspected" and event["count"] == 6
    assert not any(ip in str(event) for ip in ips)  # no IP in the event
    rig.clock.advance(timedelta(minutes=15))
    for ip in ips[:6]:
        with rig.client(ip) as c:
            resume(c)
    assert len(rig.rstore.events) == 2  # a new window writes its own row


def test_locked_tries_do_not_inflate_the_global_counter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rig = Rig(_settings(monkeypatch, RESUME_GLOBAL_ALERT_THRESHOLD="8"))
    with rig.client(IP_A) as c:
        for _ in range(30):
            resume(c)
    assert rig.rstore.events == []  # 5 real wrong tries, 25 refused


# ------------------------------------------------------------------ POST /api/sessions (D5)


def test_31st_session_from_one_ip_in_an_hour_is_429(rig: Rig) -> None:
    with rig.client(IP_A) as a, rig.client(IP_B) as b:
        for _ in range(30):
            assert a.post("/api/sessions", headers=ORIGIN).status_code == 201
        r = a.post("/api/sessions", headers=ORIGIN)
        assert r.status_code == 429 and r.json()["error"]["code"] == "RATE_LIMITED"
        assert 0 < int(r.headers["Retry-After"]) <= 3600
        assert len(rig.store.rows) == 30  # the refused call created nothing
        assert b.post("/api/sessions", headers=ORIGIN).status_code == 201
        rig.clock.advance(timedelta(hours=1))
        assert a.post("/api/sessions", headers=ORIGIN).status_code == 201


# ------------------------------------------------------------------ admin login, privacy


async def test_6th_admin_login_attempt_is_locked_then_allowed_after_15_min(rig: Rig) -> None:
    lim = rig.limiter
    for _ in range(5):
        attempt = await lim.admin_login_attempt("Asha", IP_A)
        assert attempt.allowed
        await lim.admin_login_failed("Asha", IP_A, attempt)
    sixth = await lim.admin_login_attempt("asha", IP_A)  # same account, case-insensitive
    assert not sixth.allowed and sixth.retry_after == 15 * 60
    assert (await lim.admin_login_attempt("asha", IP_B)).allowed  # other IP unaffected (D4)
    assert (await lim.admin_login_attempt("ravi", IP_A)).allowed  # other account unaffected
    assert [e["kind"] for e in rig.rstore.events] == ["admin_lockout"]
    rig.clock.advance(timedelta(minutes=15, seconds=1))
    assert (await lim.admin_login_attempt("asha", IP_A)).allowed


async def test_admin_login_ok_resets_the_counter(rig: Rig) -> None:
    lim = rig.limiter
    for _ in range(4):
        await lim.admin_login_failed("asha", IP_A, await lim.admin_login_attempt("asha", IP_A))
    await lim.admin_login_ok("asha", IP_A)
    for _ in range(5):
        assert (await lim.admin_login_attempt("asha", IP_A)).allowed


def test_raw_ips_and_usernames_never_appear_in_stored_rows(rig: Rig) -> None:
    with rig.client(IP_A) as c:
        c.post("/api/sessions", headers=ORIGIN)
        for _ in range(6):
            resume(c)
    asyncio.run(rig.limiter.admin_login_attempt("asha", IP_A))
    assert rig.rstore.rows
    blob = repr(rig.rstore.rows) + repr(rig.rstore.events)
    for secret in (IP_A, "asha", "203.0.113"):
        assert secret not in blob
    for (_, key, _), _row in rig.rstore.rows.items():
        assert isinstance(key, bytes) and len(key) == 32


def test_keys_are_domain_separated() -> None:
    assert keys.ip_key("k", IP_A) == keys.ip_key("k", IP_A)
    assert keys.ip_key("k", IP_A) != keys.ip_key("k2", IP_A)
    assert keys.ip_key("k", IP_A) != keys.user_ip_key("k", IP_A, IP_A)
    assert keys.global_key("k") != keys.ip_key("k", "global")
    assert keys.ip_key("k", None) == keys.ip_key("k", "unknown")  # no IP: one shared, closed bucket


# ------------------------------------------------------------------ generic API / concurrency


async def test_parallel_acquires_are_counted_exactly(rig: Rig) -> None:
    key = keys.ip_key("k", IP_A)
    results = await asyncio.gather(
        *[
            rig.limiter.acquire("ai_global", key, limit=7, window=timedelta(hours=1))
            for _ in range(50)
        ]
    )
    assert sum(r.allowed for r in results) == 7
    again = await rig.limiter.bump("ai_global", key, window=timedelta(hours=1))
    assert again == 8


async def test_parallel_wrong_resume_guesses_cannot_exceed_5_lookups(rig: Rig) -> None:
    attempts = await asyncio.gather(*[rig.limiter.resume_attempt(IP_A) for _ in range(40)])
    assert sum(a.allowed for a in attempts) == 5
    assert RESUME_IP in {k[0] for k in rig.rstore.rows}


def test_limiter_write_failure_keeps_the_students_404_not_500(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    rig = Rig(_settings(monkeypatch, RESUME_GLOBAL_ALERT_THRESHOLD="1"))

    async def boom(*_a: object, **_k: object) -> bool:
        raise RuntimeError("db down for 203.0.113.7 ZZZZZZ")

    monkeypatch.setattr(rig.rstore, "security_event", boom)
    with rig.client(IP_A) as c:
        r = resume(c)
    assert r.status_code == 404 and r.json()["error"]["code"] == "INVALID_CODE"
    assert any("rate limiter write failed" in m for m in caplog.messages)
    assert IP_A not in caplog.text and "ZZZZZZ" not in caplog.text
