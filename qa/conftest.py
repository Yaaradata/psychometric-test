"""Shared QA fixtures. The suites drive the real FastAPI app from `api/` over HTTP.

No network and no real key: placeholders for required settings, in-memory session store, frozen
clock (6-minute and 7-day rules). Real PostgreSQL 16 is used by the suites that need the DB, via
TEST_DATABASE_URL (set in CI); they skip nothing, they are only run where it is set (see qa.yml).
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

API = Path(__file__).resolve().parents[1] / "api"
sys.path.insert(0, str(API))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.session.service import SessionService  # noqa: E402
from tests.fakes import FakeStore  # noqa: E402

ORIGIN = {"Origin": "https://localhost:3000"}
REQUIRED = [
    "DATABASE_URL_STUDENT",
    "DATABASE_URL_ADMIN",
    "OPENROUTER_API_KEY",
    "RESUME_CODE_PEPPER",
    "RATE_LIMIT_KEY",
    "ADMIN_SESSION_SECRET",
]


class FakeClock:
    """The one clock the app reads; tests move it instead of sleeping."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


class Harness:
    def __init__(self, client: TestClient, store: FakeStore, clock: FakeClock) -> None:
        self.client, self.store, self.clock = client, store, clock

    def start(self) -> tuple[str, str]:
        """A new student: returns (token, resume code). The browser's cookie jar is cleared."""
        r = self.client.post("/api/sessions", headers=ORIGIN)
        assert r.status_code == 201, r.text
        m = re.search(r"cg_session=([^;]+)", r.headers["set-cookie"])
        assert m
        self.client.cookies.clear()
        return m.group(1), str(r.json()["resume_code"])

    def me(self, token: str):  # type: ignore[no-untyped-def]
        return self.client.get("/api/sessions/me", headers={"X-Session": token})

    def cont(self, token: str, seq: int):  # type: ignore[no-untyped-def]
        return self.client.post(
            "/api/sessions/me/continue",
            headers={**ORIGIN, "X-Session": token},
            json={"client_seq": seq},
        )

    def resume(self, code: str, client: TestClient | None = None):  # type: ignore[no-untyped-def]
        return (client or self.client).post(
            "/api/sessions/resume", headers=ORIGIN, json={"code": code}
        )

    @property
    def row(self):  # type: ignore[no-untyped-def]
        (row,) = self.store.rows.values()
        return row


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> Iterator[Harness]:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    settings = Settings(_env_file=None)
    app = create_app(settings)
    store, clock = FakeStore(), FakeClock()
    app.state.session_service = SessionService(store, settings, clock)
    with TestClient(app) as client:
        yield Harness(client, store, clock)
