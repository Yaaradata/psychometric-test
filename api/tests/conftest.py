from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

REQUIRED = [
    "DATABASE_URL_STUDENT",
    "DATABASE_URL_ADMIN",
    "OPENROUTER_API_KEY",
    "RESUME_CODE_PEPPER",
    "RATE_LIMIT_KEY",
    "ADMIN_SESSION_SECRET",
]


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    return monkeypatch


@pytest.fixture
def client(env: pytest.MonkeyPatch) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None))) as c:
        yield c
