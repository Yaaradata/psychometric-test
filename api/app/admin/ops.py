"""Admin metrics and review logs (FR-52, FR-57, tech spec §10.3, ADR-0007), admin pool only.

Everything here reads the `v_metric_*` views or the session-free log tables. No query joins to
`session`, and no result holds a session id, a trace ref or a resume code (C10).
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.admin.csvsafe import to_csv
from app.safety.errors import ApiError
from app.session.clock import Clock, utcnow

LOGS = {
    "unmatched-ideas": ("unmatched_idea_log", "idea_text_masked", "group_code"),
    "missing-degrees": ("missing_degree_log", "degree_text_masked", "NULL::text"),
}
CSV_ROW_CAP = 10_000
HOURLY_WINDOW = timedelta(hours=24)


def _bad(path: str, kind: str) -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", {"fields": [{"path": path, "type": kind}]})


def _enc(*parts: Any) -> str:
    return base64.urlsafe_b64encode(json.dumps(parts).encode()).decode()


def _dec(cursor: str | None, n: int) -> list[Any] | None:
    if not cursor:
        return None
    try:
        parts = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except ValueError:
        raise _bad("cursor", "invalid") from None
    if not isinstance(parts, list) or len(parts) != n:
        raise _bad("cursor", "invalid")
    return parts


def _num(v: Any) -> float | None:
    return None if v is None else float(v)


def _int(v: Any) -> int | None:
    return None if v is None else int(v)


@dataclass(frozen=True, slots=True)
class Period:
    start: datetime
    end: datetime  # exclusive


def period(frm: date | None, to: date | None, now: datetime) -> Period:
    """`from` and `to` are inclusive dates (UTC). Default: the last 30 days up to now."""
    if frm is not None and to is not None and frm > to:
        raise _bad("from", "range")
    end = (
        datetime.combine(to + timedelta(days=1), time.min, UTC)
        if to
        else now + timedelta(seconds=1)
    )
    start = datetime.combine(frm, time.min, UTC) if frm else end - timedelta(days=30)
    return Period(start, end)


class OpsAdmin:
    def __init__(self, engine: AsyncEngine, clock: Clock = utcnow) -> None:
        self.engine = engine
        self.clock = clock

    # ---- metrics ------------------------------------------------------------------------

    async def metrics(
        self, *, frm: date | None, to: date | None, ai_enabled: bool
    ) -> dict[str, Any]:
        now = self.clock()
        per = period(frm, to, now)
        hour = now.replace(minute=0, second=0, microsecond=0)
        # The hourly series covers the last 24 hours unless the caller picked a period.
        h_from, h_to = (
            (per.start, per.end)
            if frm or to
            else (hour - HOURLY_WINDOW + timedelta(hours=1), per.end)
        )
        async with self.engine.connect() as conn:

            async def one(sql: str, **args: Any) -> dict[str, Any]:
                row = (await conn.execute(text(sql), args)).mappings().first()
                return dict(row) if row else {}

            done = await one("SELECT * FROM v_metric_completion")
            timed = await one("SELECT * FROM v_metric_time_taken")
            ratings = await one("SELECT * FROM v_metric_ratings")
            ai = await one("SELECT * FROM v_metric_ai_pass_rate")
            det = await one("SELECT * FROM v_metric_determinism")
            fb = await one("SELECT * FROM v_metric_fallback_sessions")
            breaker = await one("SELECT * FROM v_metric_ai_breaker")
            ideas = await one(
                "SELECT COALESCE(sum(times_logged), 0) AS n FROM v_metric_unmatched_ideas"
            )
            degrees = await one(
                "SELECT COALESCE(sum(times_logged), 0) AS n FROM v_metric_missing_degrees"
            )
            now_hour = await one(
                "SELECT COALESCE(sum(calls), 0) AS calls, "
                "COALESCE(sum(tokens_in + tokens_out), 0) AS tokens "
                "FROM v_metric_ai_hourly WHERE hour_start = :h",
                h=hour,
            )
            hourly = (
                (
                    await conn.execute(
                        text(
                            "SELECT hour_start, calls, tokens_in, tokens_out, skipped_by_breaker, "
                            "breaker_opened FROM v_metric_ai_hourly "
                            "WHERE hour_start >= :a AND hour_start < :b ORDER BY hour_start"
                        ),
                        {"a": h_from, "b": h_to},
                    )
                )
                .mappings()
                .all()
            )
            mix = (
                await conn.execute(text("SELECT category, reason, n FROM v_metric_fallback_mix"))
            ).all()
            sec = (
                (
                    await conn.execute(
                        text(
                            "SELECT kind, at, count FROM security_event "
                            "WHERE at >= :a AND at < :b ORDER BY at DESC LIMIT 500"
                        ),
                        {"a": per.start, "b": per.end},
                    )
                )
                .mappings()
                .all()
            )

        counts = {f"{c}.{r}": int(n) for c, r, n in mix}
        out: dict[str, Any] = {
            "sessions_started": _int(done.get("sessions_c1_answered")),
            "finish_rate": _num(done.get("finish_rate_excl_distress")),
            "distress_stops": _int(done.get("sessions_distress_stopped")),
            "time_taken_median_s": _scaled(timed.get("median_minutes")),
            "time_taken_p80_s": _scaled(timed.get("p80_minutes")),
            "sounds_like_you_mean": _num(ratings.get("sounds_like_you_mean")),
            "clarity_rise_mean": _num(ratings.get("clarity_rise_mean")),
            "clarity_rise_share": _num(ratings.get("clarity_rose_share")),
            "ai_pass_rate": _num(ai.get("pass_rate")),
            "sessions_without_fallback_share": _num(fb.get("share_without_fallback")),
            "determinism_replay_ok_share": _num(det.get("identical_rate")),
            "fallback_counts": counts,
            "template_reports": counts.get("template_report.template", 0),
            "unmatched_ideas": int(ideas.get("n", 0)),
            "missing_degrees": int(degrees.get("n", 0)),
            "ai_calls_last_hour": int(now_hour.get("calls", 0)),
            "ai_tokens_last_hour": int(now_hour.get("tokens", 0)),
            "ai_breaker_open": bool(breaker.get("open_now", False)),
            "ai_enabled": ai_enabled,
            "ai_hourly": [
                {
                    "hour_start": r["hour_start"],
                    "calls": int(r["calls"]),
                    "tokens": int(r["tokens_in"]) + int(r["tokens_out"]),
                    "skipped_by_breaker": int(r["skipped_by_breaker"]),
                    "breaker_opened": int(r["breaker_opened"]),
                }
                for r in hourly
            ],
            "security_events": [
                {"kind": r["kind"], "at": r["at"], "count": r["count"]} for r in sec
            ],
        }
        return {k: v for k, v in out.items() if v is not None}

    # ---- review logs (FR-52) --------------------------------------------------------------

    async def review_log(
        self,
        log: str,
        *,
        fmt: Literal["json", "csv"],
        cursor: str | None,
        limit: int,
    ) -> dict[str, Any] | str:
        spec = LOGS.get(log)
        if spec is None:
            raise ApiError(404, "NOT_FOUND")
        table, text_col, group_expr = spec
        after = _dec(cursor, 1) if fmt == "json" else None
        args: dict[str, Any] = {"lim": (limit if fmt == "json" else CSV_ROW_CAP) + 1}
        where = ""
        if after:
            try:
                args["c"] = int(after[0])
            except (TypeError, ValueError):
                raise _bad("cursor", "invalid") from None
            where = "WHERE id < :c"
        async with self.engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text(
                            f"SELECT id, {text_col} AS masked_text, stage, "  # noqa: S608
                            f"{group_expr} AS grp, created_at FROM {table} {where} "
                            "ORDER BY id DESC LIMIT :lim"
                        ),
                        args,
                    )
                )
                .mappings()
                .all()
            )
        more = len(rows) > (limit if fmt == "json" else CSV_ROW_CAP)
        rows = rows[: limit if fmt == "json" else CSV_ROW_CAP]
        if fmt == "csv":
            return to_csv(
                ["masked_text", "stage", "group", "degree", "created_at"],
                [(r["masked_text"], r["stage"], r["grp"], None, r["created_at"]) for r in rows],
            )
        return {
            "items": [
                {
                    "masked_text": r["masked_text"],
                    "stage": r["stage"],
                    "group": r["grp"],
                    "degree": None,
                    "created_at": r["created_at"],
                }
                for r in rows
            ],
            "next_cursor": _enc(rows[-1]["id"]) if more and rows else None,
        }

    # ---- flagged sessions (GD-4) ----------------------------------------------------------

    async def flagged(self, *, cursor: str | None, limit: int) -> dict[str, Any]:
        after = _dec(cursor, 2)
        args: dict[str, Any] = {"lim": limit + 1}
        where = ""
        if after:
            try:
                args["d"], args["f"] = date.fromisoformat(str(after[0])), UUID(str(after[1]))
                where = "WHERE (created_on, flag_id) < (:d, :f)"
            except (TypeError, ValueError):
                raise _bad("cursor", "invalid") from None
        async with self.engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text(
                            "SELECT flag_id, level, source, masked_excerpt, stage, reviewed, "
                            "created_on "
                            f"FROM distress_flag {where} "  # noqa: S608
                            "ORDER BY created_on DESC, flag_id DESC LIMIT :lim"
                        ),
                        args,
                    )
                )
                .mappings()
                .all()
            )
        more = len(rows) > limit
        rows = rows[:limit]
        return {
            "items": [
                {
                    "flag_id": str(r["flag_id"]),
                    "level": r["level"],
                    "source": r["source"],
                    "masked_excerpt": r["masked_excerpt"],
                    "stage": r["stage"],
                    "reviewed": r["reviewed"],
                    "created_on": r["created_on"],
                }
                for r in rows
            ],
            "next_cursor": (
                _enc(rows[-1]["created_on"].isoformat(), str(rows[-1]["flag_id"]))
                if more and rows
                else None
            ),
        }


def _scaled(minutes: Any) -> float | None:
    return None if minutes is None else round(float(minutes) * 60, 1)
