"""Nightly purge (TM I11, C12; architecture §7).

| data                                   | rule                      | how                       |
| `ai_call.input_masked`, `.output`      | older than 30 days        | set to NULL, row kept     |
| `distress_flag`                        | older than 90 days        | DELETE                    |
| `rate_limit`                           | window older than 1 day   | DELETE                    |
| `security_event`                       | older than 90 days        | DELETE                    |

Runs as `app_admin` (migration 0006/0014 grants exactly these rights). Time comes from the
caller, never from the database, so a test can freeze it. One transaction: the deletes and the
`purge_run` audit row commit together. Only counts are logged or audited.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from opentelemetry import trace
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.admin.auth import audit

log = logging.getLogger("app.jobs.purge")
tracer = trace.get_tracer("app.jobs")

AI_CALL_TEXT_DAYS = 30
DISTRESS_FLAG_DAYS = 90
RATE_LIMIT_DAYS = 1
SECURITY_EVENT_DAYS = 90


@dataclass(frozen=True, slots=True)
class PurgeResult:
    ai_call_text_cleared: int
    distress_flags_deleted: int
    rate_limits_deleted: int
    security_events_deleted: int


async def run_purge(engine: AsyncEngine, now: datetime) -> PurgeResult:
    """Remove what is past its retention at `now` (a timezone-aware moment) and audit the run."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    with tracer.start_as_current_span("jobs.purge") as span:
        async with engine.begin() as conn:
            ai = await conn.execute(
                text(
                    "UPDATE ai_call SET input_masked = NULL, output = NULL, text_purged_at = :now "
                    "WHERE created_at < :cut AND text_purged_at IS NULL"
                ),
                {"now": now, "cut": now - timedelta(days=AI_CALL_TEXT_DAYS)},
            )
            # created_on is a date: a flag from the day exactly 90 days back is kept.
            flags = await conn.execute(
                text("DELETE FROM distress_flag WHERE created_on < :cut"),
                {"cut": (now - timedelta(days=DISTRESS_FLAG_DAYS)).date()},
            )
            rates = await conn.execute(
                text("DELETE FROM rate_limit WHERE window_start < :cut"),
                {"cut": now - timedelta(days=RATE_LIMIT_DAYS)},
            )
            sec = await conn.execute(
                text("DELETE FROM security_event WHERE at < :cut"),
                {"cut": now - timedelta(days=SECURITY_EVENT_DAYS)},
            )
            result = PurgeResult(
                ai_call_text_cleared=int(ai.rowcount),
                distress_flags_deleted=int(flags.rowcount),
                rate_limits_deleted=int(rates.rowcount),
                security_events_deleted=int(sec.rowcount),
            )
            await audit(
                conn,
                actor_id=None,
                actor="system:purge",
                action="purge_run",
                detail={"at": now.isoformat(), **asdict(result)},
            )
        for name, value in asdict(result).items():
            span.set_attribute(f"purge.{name}", value)
        log.info("purge run: %s", asdict(result))
        return result
