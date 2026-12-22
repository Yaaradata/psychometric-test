from collections.abc import Iterator
from pathlib import Path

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


REPO_PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


@pytest.fixture(autouse=True)
def _prompts_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app loads prompts at startup; in tests they come from the repo's prompts/ folder."""
    monkeypatch.setenv("PROMPTS_DIR", str(REPO_PROMPTS))


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    return monkeypatch


@pytest.fixture
def client(env: pytest.MonkeyPatch) -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None))) as c:
        yield c
