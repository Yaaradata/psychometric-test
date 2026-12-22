"""One place for "now", so tests can freeze it (AC-03)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

Clock = Callable[[], datetime]

SESSION_TTL = timedelta(days=7)


def utcnow() -> datetime:
    return datetime.now(UTC)
