"""Shared QA fixtures. The suites drive the real FastAPI app from `api/` over HTTP.

No network and no real key: placeholders for required settings, in-memory session store, frozen
clock (6-minute and 7-day rules). Suites that need real PostgreSQL 16 read TEST_DATABASE_URL (CI).
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from harness import REQUIRED, FakeClock, FakeStore, Harness  # isort: skip

from app.ai.fake import FakeGateway  # noqa: E402
from app.config import Settings  # noqa: E402
from app.conversation.ai import ConversationAi  # noqa: E402
from app.conversation.controller import Controller  # noqa: E402
from app.conversation.service import ConversationService  # noqa: E402
from app.conversation.slots import Catalogue  # noqa: E402
from app.main import create_app  # noqa: E402
from app.ratelimit import RateLimiter  # noqa: E402
from app.session.service import SessionService  # noqa: E402
from tests.fakes import FakeRateStore, SessionRowConversationStore  # noqa: E402

pytest_plugins = ["safety_fixtures"]  # fixtures for suites/safety

REPO_PROMPTS = Path(__file__).resolve().parents[1] / "prompts"


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> Iterator[Harness]:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    # The app loads and hashes prompts at startup (YAA-67); here they come from the repo.
    monkeypatch.setenv("PROMPTS_DIR", str(REPO_PROMPTS))
    settings = Settings(_env_file=None)
    app = create_app(settings)
    store, clock = FakeStore(), FakeClock()
    app.state.session_service = SessionService(store, settings, clock)
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, clock)  # no DB in the suites
    # The chat routes build a Postgres store unless one is set; the suites have no database.
    ctl = Controller(
        Catalogue(),
        ConversationAi(FakeGateway(), {}),
        distress_terms=(),
        distress_copy={},
    )
    app.state.conversation_service = ConversationService(
        SessionRowConversationStore(store), ctl, clock
    )
    with TestClient(app) as client:
        yield Harness(client, store, clock)
