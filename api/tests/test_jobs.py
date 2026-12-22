"""Nightly maintenance rules that need no database (YAA-85): schedule and config guards."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.jobs.runner import next_run, schedule_forever


def test_next_run_is_the_next_local_0230() -> None:
    ist = "Asia/Kolkata"  # UTC+5:30, so 02:30 IST is 21:00 UTC the day before
    before = datetime(2026, 12, 20, 20, 0, tzinfo=UTC)
    assert next_run(before, "02:30", ist) == datetime(2026, 12, 20, 21, 0, tzinfo=UTC)
    after = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)  # exactly at the slot: next one is a day on
    assert next_run(after, "02:30", ist) == datetime(2026, 12, 21, 21, 0, tzinfo=UTC)


async def test_scheduler_sleeps_to_the_slot_runs_and_survives_a_failed_run(
    env: pytest.MonkeyPatch,
) -> None:
    settings = Settings(_env_file=None)
    now = [datetime(2026, 12, 20, 20, 0, tzinfo=UTC)]
    slept: list[float] = []
    calls: list[int] = []

    async def sleep(s: float) -> None:
        slept.append(s)
        now[0] += timedelta(seconds=s)
        if len(slept) == 3:
            raise asyncio.CancelledError

    async def run() -> None:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database down")

    with pytest.raises(asyncio.CancelledError):
        await schedule_forever(run, settings, lambda: now[0], sleep)
    assert slept == [3600.0, 86400.0, 86400.0] and len(calls) == 2


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MAINTENANCE_AT", "2:30"),
        ("MAINTENANCE_AT", "25:00"),
        ("MAINTENANCE_TZ", "Mars/Olympus"),
        ("REPLAY_BATCH", "0"),
        ("REPLAY_BATCH", "501"),
    ],
)
def test_a_bad_maintenance_setting_stops_startup(
    env: pytest.MonkeyPatch, name: str, value: str
) -> None:
    env.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
