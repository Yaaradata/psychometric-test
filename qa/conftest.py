"""Shared QA fixtures. The suites drive the real FastAPI app from `api/` over HTTP.

No network and no real key: placeholders for required settings, in-memory session store, frozen
clock (6-minute and 7-day rules). Suites that need real PostgreSQL 16 read TEST_DATABASE_URL (CI).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from harness import REQUIRED, FakeClock, FakeStore, Harness  # isort: skip

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.ratelimit import RateLimiter  # noqa: E402
from app.session.service import SessionService  # noqa: E402
from tests.fakes import FakeRateStore  # noqa: E402

pytest_plugins = ["safety_fixtures"]  # fixtures for suites/safety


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
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, clock)  # no DB in the suites
    with TestClient(app) as client:
        yield Harness(client, store, clock)
