"""Quiz persistence. `QuizStore` is the interface the service uses; `PgQuizStore` is the
PostgreSQL implementation (role `app_student`: SELECT/INSERT/UPDATE on quiz_response,
interest_score, session; SELECT on confirmation_round and kb_live_deep_dive_sets).

`save` is one transaction: the `last_seq` guard on `session`, the answer row, the state change
and (when the interest stage ends) the 10 interest_score rows. If another request took the
number first it changes nothing and returns False.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.quiz.content import QUIZ_VERSION
from app.quiz.flow import RcQuestion


@dataclass(frozen=True)
class StoredAnswer:
    item_id: str
    kind: str  # activity | strength | tie_breaker | reality_check
    area: str | None
    value: str
    points: int | None
    client_seq: int


@dataclass(frozen=True)
class ScoreRow:
    area: str
    raw_points: int
    max_points: int
    score: int
    band: str
    rank: int
    worth_exploring: bool
    tie_break: str | None


class QuizStore(Protocol):
    async def answers(self, session_id: UUID) -> list[StoredAnswer]:
        """In the order they were answered (client_seq)."""

    async def idea_career(self, session_id: UUID) -> str | None:
        """The career id the student chose at confirmation, None when 'none' or not decided."""

    async def reality_set(self, career_id: str) -> list[RcQuestion]:
        """Approved reality-check questions for a career, in q_no order; [] when there is none."""

    async def save(
        self,
        session_id: UUID,
        now: datetime,
        answer: StoredAnswer,
        *,
        from_state: str,
        state: str,
        slot: str | None,
        scores: list[ScoreRow] | None,
    ) -> bool:
        """False when `last_seq` is no longer `answer.client_seq - 1` (nothing was written)."""


class PgQuizStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def answers(self, session_id: UUID) -> list[StoredAnswer]:
        async with self._engine.connect() as conn:
            res = await conn.execute(
                text(
                    "SELECT item_id, kind, area, value, points, client_seq FROM quiz_response "
                    "WHERE session_id = :id ORDER BY client_seq"
                ),
                {"id": session_id},
            )
            return [StoredAnswer(*r) for r in res.all()]

    async def idea_career(self, session_id: UUID) -> str | None:
        async with self._engine.connect() as conn:
            res = await conn.execute(
                text("SELECT idea_choice FROM confirmation_round WHERE session_id = :id"),
                {"id": session_id},
            )
            row = res.first()
            return row[0] if row and row[0] and row[0] != "none" else None

    async def reality_set(self, career_id: str) -> list[RcQuestion]:
        async with self._engine.connect() as conn:
            res = await conn.execute(
                text(
                    "SELECT id, question FROM kb_live_deep_dive_sets "
                    "WHERE career_id = :c ORDER BY q_no"
                ),
                {"c": career_id},
            )
            return [RcQuestion(r[0], r[1]) for r in res.all()]

    async def save(
        self,
        session_id: UUID,
        now: datetime,
        answer: StoredAnswer,
        *,
        from_state: str,
        state: str,
        slot: str | None,
        scores: list[ScoreRow] | None,
    ) -> bool:
        async with self._engine.begin() as conn:
            res = await conn.execute(
                text(
                    "UPDATE session SET last_activity_at = :now, last_seq = :seq, "
                    "state = :state, current_slot = :slot "
                    "WHERE id = :id AND last_seq = :seq - 1"
                ),
                {
                    "now": now,
                    "seq": answer.client_seq,
                    "state": state,
                    "slot": slot,
                    "id": session_id,
                },
            )
            if not res.rowcount:
                return False
            # DO NOTHING: a reality-check question id must never equal a quiz item id, or that
            # answer would be dropped silently (the session row above already moved on).
            await conn.execute(
                text(
                    "INSERT INTO quiz_response (session_id, item_id, item_version, kind, area, "
                    "value, points, client_seq, answered_at) VALUES (:id, :item, :ver, :kind, "
                    ":area, :value, :points, :seq, :now) "
                    "ON CONFLICT (session_id, item_id) DO NOTHING"
                ),
                {
                    "id": session_id, "item": answer.item_id, "ver": QUIZ_VERSION,
                    "kind": answer.kind, "area": answer.area, "value": answer.value,
                    "points": answer.points, "seq": answer.client_seq, "now": now,
                },
            )  # fmt: skip
            if state != from_state:
                await conn.execute(
                    text(
                        "INSERT INTO session_event (session_id, at, kind, from_state, to_state) "
                        "VALUES (:id, :at, 'state_change', :f, :t)"
                    ),
                    {"id": session_id, "at": now, "f": from_state, "t": state},
                )
            for s in scores or []:
                await conn.execute(
                    text(
                        "INSERT INTO interest_score (session_id, area, raw_points, max_points, "
                        "score, band, rank, worth_exploring, tie_break) VALUES (:id, :area, :raw, "
                        ":max, :score, :band, :rank, :worth, :tie) ON CONFLICT DO NOTHING"
                    ),
                    {
                        "id": session_id, "area": s.area, "raw": s.raw_points,
                        "max": s.max_points, "score": s.score, "band": s.band, "rank": s.rank,
                        "worth": s.worth_exploring, "tie": s.tie_break,
                    },
                )  # fmt: skip
            return True
