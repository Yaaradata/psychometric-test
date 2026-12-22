"""Per-session AI budget and the `ai_call` log (ai-call-design §2, §9; ADR-0005).

`AiStore` is the interface; `PgAiStore` runs as `app_student`, which has SELECT/INSERT/UPDATE on
`session` and INSERT only on `ai_call` (0006 grants). So each `ai_call` row is written once, with
its final values.

Reservations are single atomic statements, so parallel requests for one session can never spend
more than the cap:
* conversation: `ai_calls_used + 1 WHERE ai_calls_used < cap` (the CHECK caps it at 20 anyway);
* report: `report_call_used := true WHERE NOT report_call_used` (the one reserved slot; its single
  retry is inside the slot and is not reserved again).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


@dataclass(frozen=True, slots=True)
class Reservation:
    calls_used: int  # ai_calls_used after this reservation (unchanged for the report slot)
    trace_ref: UUID  # the session's random trace id, for the tracer and the row (never the id)


@dataclass(frozen=True, slots=True)
class AiCallRow:
    session_id: UUID
    trace_ref: UUID | None
    job: str
    slot: str | None
    attempt: int
    model_requested: str
    model_used: str | None
    provider_used: str | None
    prompt_version: str
    prompt_sha: str
    masker_version: str
    input_masked: Any
    input_sha: str
    output: Any
    status: str
    http_status: int | None = None
    error_code: str | None = None
    validation_errors: tuple[str, ...] = ()
    latency_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    fallback: str = "none"


class AiStore(Protocol):
    async def reserve_conversation_call(self, session_id: UUID, cap: int) -> Reservation | None:
        """Take one of the `cap` conversation calls, or None when they are used up."""

    async def reserve_report_call(self, session_id: UUID) -> Reservation | None:
        """Take the one reserved report slot, or None when it was already taken."""

    async def set_tap_only(self, session_id: UUID, reason: str) -> bool:
        """Switch the session to tap_only for good (FB-2). True if it was in ai mode."""

    async def insert_call(self, row: AiCallRow) -> int:
        """Write one `ai_call` row; returns its id."""


class PgAiStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def reserve_conversation_call(self, session_id: UUID, cap: int) -> Reservation | None:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "UPDATE session SET ai_calls_used = ai_calls_used + 1 "
                    "WHERE id = :id AND ai_calls_used < :cap "
                    "RETURNING ai_calls_used, trace_ref"
                ),
                {"id": session_id, "cap": cap},
            )
            row = res.first()
            return Reservation(int(row[0]), row[1]) if row else None

    async def reserve_report_call(self, session_id: UUID) -> Reservation | None:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "UPDATE session SET report_call_used = true "
                    "WHERE id = :id AND NOT report_call_used "
                    "RETURNING ai_calls_used, trace_ref"
                ),
                {"id": session_id},
            )
            row = res.first()
            return Reservation(int(row[0]), row[1]) if row else None

    async def set_tap_only(self, session_id: UUID, reason: str) -> bool:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "UPDATE session SET mode = 'tap_only', mode_reason = :r "
                    "WHERE id = :id AND mode = 'ai'"
                ),
                {"id": session_id, "r": reason},
            )
            return bool(res.rowcount)

    async def insert_call(self, row: AiCallRow) -> int:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "INSERT INTO ai_call (session_id, trace_ref, job, slot, attempt, "
                    "model_requested, model_used, provider_used, prompt_version, prompt_sha, "
                    "masker_version, input_masked, input_sha, output, status, http_status, "
                    "error_code, validation_errors, latency_ms, tokens_in, tokens_out, cost_usd, "
                    "fallback) VALUES (:session_id, :trace_ref, :job, :slot, :attempt, "
                    ":model_requested, :model_used, :provider_used, :prompt_version, :prompt_sha, "
                    ":masker_version, CAST(:input_masked AS jsonb), :input_sha, "
                    "CAST(:output AS jsonb), :status, :http_status, :error_code, "
                    ":validation_errors, :latency_ms, :tokens_in, :tokens_out, :cost_usd, "
                    ":fallback) RETURNING id"
                ),
                {
                    "session_id": row.session_id,
                    "trace_ref": row.trace_ref,
                    "job": row.job,
                    "slot": row.slot,
                    "attempt": row.attempt,
                    "model_requested": row.model_requested,
                    "model_used": row.model_used,
                    "provider_used": row.provider_used,
                    "prompt_version": row.prompt_version,
                    "prompt_sha": row.prompt_sha,
                    "masker_version": row.masker_version,
                    "input_masked": _json(row.input_masked),
                    "input_sha": row.input_sha,
                    "output": _json(row.output),
                    "status": row.status,
                    "http_status": row.http_status,
                    "error_code": row.error_code,
                    "validation_errors": list(row.validation_errors),
                    "latency_ms": row.latency_ms,
                    "tokens_in": row.tokens_in,
                    "tokens_out": row.tokens_out,
                    "cost_usd": row.cost_usd,
                    "fallback": row.fallback,
                },
            )
            return int(res.scalar_one())


def _json(value: Any) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False)
