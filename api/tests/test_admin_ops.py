"""Admin ops rules that need no database (YAA-85): CSV formula guard, schedule, config, guards."""

from __future__ import annotations

import asyncio
import csv
import io
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.admin.csvsafe import neutralise, to_csv
from app.admin.ops import period
from app.config import Settings
from app.jobs.runner import next_run, schedule_forever
from app.main import create_app
from app.safety.errors import ApiError


@pytest.mark.parametrize("lead", ["=", "+", "-", "@", "\t", "\r", "\n"])
def test_a_cell_starting_with_a_formula_character_gets_a_leading_apostrophe(lead: str) -> None:
    assert neutralise(f"{lead}SUM(A1)") == f"'{lead}SUM(A1)"


def test_safe_cells_are_untouched_and_none_is_empty() -> None:
    assert neutralise("hello = world") == "hello = world"
    assert neutralise(None) == ""
    assert neutralise(date(2026, 12, 1)) == "2026-12-01"
    assert neutralise(datetime(2026, 12, 1, 9, 0, tzinfo=UTC)).startswith("2026-12-01T09:00")


def test_csv_round_trip_has_no_cell_that_starts_a_formula() -> None:
    rows = [("=1+1", "ok"), ("+cmd", "-1"), ("@x", 'quote " and, comma'), ("a\n=b", None)]
    out = list(csv.reader(io.StringIO(to_csv(["=h", "b"], rows))))
    assert out[0] == ["'=h", "b"]
    assert [r[0] for r in out[1:]] == ["'=1+1", "'+cmd", "'@x", "a\n=b"]
    assert all(not cell.startswith(("=", "+", "-", "@")) for r in out for cell in r)


def test_period_defaults_to_30_days_and_checks_the_order() -> None:
    now = datetime(2026, 12, 20, 12, tzinfo=UTC)
    p = period(None, None, now)
    assert p.end > now and p.end - p.start == timedelta(days=30)
    p = period(date(2026, 12, 1), date(2026, 12, 3), now)
    assert (p.start, p.end) == (
        datetime(2026, 12, 1, tzinfo=UTC),
        datetime(2026, 12, 4, tzinfo=UTC),
    )
    with pytest.raises(ApiError):
        period(date(2026, 12, 3), date(2026, 12, 1), now)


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


@pytest.fixture
def admin_client(env: pytest.MonkeyPatch) -> Iterator[TestClient]:
    env.setenv("DATABASE_URL_ADMIN", "postgresql+psycopg://app_admin:x@localhost/db")
    env.setenv("DATABASE_URL_STUDENT", "postgresql+psycopg://app_student:x@localhost/db")
    with TestClient(create_app(Settings(_env_file=None)), client=("127.0.0.1", 5000)) as c:
        yield c


@pytest.mark.parametrize(
    "path",
    [
        "/api/admin/metrics",
        "/api/admin/logs/unmatched-ideas",
        "/api/admin/logs/missing-degrees?format=csv",
        "/api/admin/flagged-sessions",
    ],
)
def test_the_new_routes_need_a_session_and_the_admin_network(
    admin_client: TestClient, path: str
) -> None:
    assert admin_client.get(path).status_code == 401
    outside = TestClient(admin_client.app, client=("203.0.113.9", 5000))
    assert outside.get(path).status_code == 404
