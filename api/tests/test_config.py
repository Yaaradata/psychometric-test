import pytest
from pydantic import ValidationError

from app.config import Settings
from tests.conftest import REQUIRED


def _load() -> Settings:
    return Settings(_env_file=None)


@pytest.mark.parametrize("name", REQUIRED)
def test_missing_required_secret_refuses_to_start(env: pytest.MonkeyPatch, name: str) -> None:
    env.delenv(name)
    with pytest.raises(ValidationError) as exc:
        _load()
    assert name.lower() in str(exc.value)


def test_secret_values_not_in_repr(env: pytest.MonkeyPatch) -> None:
    env.setenv("OPENROUTER_API_KEY", "sk-very-secret")
    assert "sk-very-secret" not in repr(_load())


def test_defaults_are_safe(env: pytest.MonkeyPatch) -> None:
    s = _load()
    assert s.app_env == "prod"
    assert s.cookie_secure is True


def test_insecure_cookie_refused_off_localhost(env: pytest.MonkeyPatch) -> None:
    env.setenv("COOKIE_SECURE", "false")
    env.setenv("WEB_BIND_HOST", "0.0.0.0")
    with pytest.raises(ValidationError):
        _load()


def test_insecure_cookie_allowed_on_localhost(env: pytest.MonkeyPatch) -> None:
    env.setenv("COOKIE_SECURE", "false")
    assert _load().cookie_secure is False
