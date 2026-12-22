"""Run the maintenance jobs once (as leader) and on a nightly schedule (architecture §2)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import Settings
from app.jobs.leader import MAINTENANCE_LOCK_KEY, leader
from app.jobs.purge import PurgeResult, run_purge
from app.jobs.replay import ReplayResult, SnapshotReader, run_replay
from app.session.clock import Clock, utcnow

log = logging.getLogger("app.jobs")


@dataclass(frozen=True, slots=True)
class MaintenanceResult:
    purge: PurgeResult
    replay: ReplayResult | None


async def run_maintenance(
    engine: AsyncEngine,
    kb: SnapshotReader | None,
    settings: Settings,
    clock: Clock = utcnow,
    *,
    purge: bool = True,
    replay: bool = True,
    lock_key: int = MAINTENANCE_LOCK_KEY,
    while_leader: Callable[[], Awaitable[None]] | None = None,
) -> MaintenanceResult | None:
    """Purge, then replay, if this caller wins the advisory lock. None = another worker leads.

    `while_leader` runs right after the lock is won (tests use it to overlap two workers).
    """
    async with leader(engine, lock_key) as is_leader:
        if not is_leader:
            log.info("maintenance skipped: another worker holds the lock")
            return None
        if while_leader is not None:
            await while_leader()
        purged = await run_purge(engine, clock()) if purge else PurgeResult(0, 0, 0, 0)
        replayed = None
        if replay and kb is not None:
            replayed = await run_replay(
                engine,
                kb,
                clock(),
                release=settings.app_release,
                batch=settings.replay_batch,
            )
        return MaintenanceResult(purged, replayed)


def next_run(now: datetime, at: str, tz: str) -> datetime:
    """The next local `HH:MM` strictly after `now`, as an aware datetime."""
    zone = ZoneInfo(tz)
    hh, mm = (int(p) for p in at.split(":"))
    local = now.astimezone(zone)
    candidate = datetime.combine(local.date(), time(hh, mm), tzinfo=zone)
    if candidate <= local:
        candidate = datetime.combine(local.date() + timedelta(days=1), time(hh, mm), tzinfo=zone)
    return candidate


async def schedule_forever(
    run: Callable[[], Awaitable[object]],
    settings: Settings,
    clock: Clock = utcnow,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Sleep to the next nightly slot, run, repeat. A failed run is logged, never fatal."""
    while True:
        now = clock()
        await sleep(
            (next_run(now, settings.maintenance_at, settings.maintenance_tz) - now).total_seconds()
        )
        try:
            await run()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("maintenance run failed")
