"""Clarity-after and "Does this sound like you?" saves (AC-48, FR-47)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.ratelimit import RateLimiter
from app.report.ratings import RatingService
from app.session.service import SessionService
from tests.conftest import REQUIRED
from tests.fakes import FakeRateStore, FakeStore, FrozenClock

ORIGIN = {"Origin": "https://localhost:3000"}


class FakeRatings:
    def __init__(self) -> None:
        self.saved: dict[tuple[UUID, str], int] = {}

    async def save(self, session_id: UUID, kind: str, value: int) -> None:
        self.saved[(session_id, kind)] = value  # last value wins, as the SQL upsert


class Env:
    def __init__(self, client: TestClient, store: FakeStore, ratings: FakeRatings) -> None:
        self.client, self.store, self.ratings = client, store, ratings

    def token(self) -> str:
        r = self.client.post("/api/sessions", headers=ORIGIN)
        m = re.search(r"cg_session=([^;]+)", r.headers["set-cookie"])
        assert m
        self.client.cookies.clear()
        return m.group(1)

    def rate(self, token: str, body: dict[str, Any]) -> Any:
        return self.client.post(
            "/api/sessions/me/ratings", json=body, headers={**ORIGIN, "X-Session": token}
        )


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[Env]:
    for n in REQUIRED:
        monkeypatch.setenv(n, "test-placeholder")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    settings = Settings(_env_file=None)
    app = create_app(settings)
    store, ratings = FakeStore(), FakeRatings()
    sessions = SessionService(store, settings, FrozenClock())
    app.state.session_service = sessions
    app.state.rate_limiter = RateLimiter(FakeRateStore(), settings, FrozenClock())
    app.state.rating_service = RatingService(sessions, ratings)
    with TestClient(app) as client:
        yield Env(client, store, ratings)


@pytest.mark.parametrize("kind", ["clarity_before", "clarity_after", "sounds_like_you"])
def test_each_kind_is_saved_and_last_value_wins(env: Env, kind: str) -> None:
    t = env.token()
    assert env.rate(t, {"kind": kind, "value": 2}).status_code == 204
    assert env.rate(t, {"kind": kind, "value": 5}).status_code == 204
    (sid,) = env.store.rows
    assert env.ratings.saved == {(sid, kind): 5}


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "clarity_after", "value": 0},
        {"kind": "clarity_after", "value": 6},
        {"kind": "other", "value": 3},
        {"kind": "clarity_after"},
        {"kind": "clarity_after", "value": 3, "x": 1},
    ],
)
def test_bad_bodies_are_422_and_nothing_is_saved(env: Env, body: dict[str, Any]) -> None:
    t = env.token()
    assert env.rate(t, body).status_code == 422
    assert env.ratings.saved == {}


def test_no_token_is_401(env: Env) -> None:
    r = env.client.post(
        "/api/sessions/me/ratings", json={"kind": "clarity_after", "value": 3}, headers=ORIGIN
    )
    assert r.status_code == 401


def test_paused_distress_session_is_409(env: Env) -> None:
    t = env.token()
    (sid,) = env.store.rows
    env.store.seed(sid, state="PAUSED_DISTRESS")
    assert env.rate(t, {"kind": "sounds_like_you", "value": 4}).status_code == 409
    assert env.ratings.saved == {}
