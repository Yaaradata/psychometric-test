"""Clarity-after and "Does this sound like you?" (1-5) saves (FR-47, AC-48). Last value wins."""

from __future__ import annotations

from typing import Literal, Protocol
from uuid import UUID

from opentelemetry import trace
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.safety.errors import ApiError
from app.session.service import SessionService

RatingKind = Literal["clarity_before", "clarity_after", "sounds_like_you"]
_tracer = trace.get_tracer("app.report")


class RatingStore(Protocol):
    async def save(self, session_id: UUID, kind: str, value: int) -> None: ...


class PgRatingStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def save(self, session_id: UUID, kind: str, value: int) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO rating (session_id, kind, value) VALUES (:id, :kind, :value) "
                    "ON CONFLICT (session_id, kind) DO UPDATE "
                    "SET value = EXCLUDED.value, updated_at = now()"
                ),
                {"id": session_id, "kind": kind, "value": value},
            )


class RatingService:
    def __init__(self, sessions: SessionService, store: RatingStore) -> None:
        self._sessions, self._store = sessions, store

    async def save(self, token: str | None, kind: RatingKind, value: int) -> None:
        row = await self._sessions.authenticate(token)
        if row.state == "PAUSED_DISTRESS":
            raise ApiError(409, "SESSION_PAUSED")
        with _tracer.start_as_current_span("report.rating") as span:
            span.set_attribute("rating.kind", kind)
            await self._store.save(row.id, kind, value)
