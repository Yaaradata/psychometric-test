"""In-memory `QuizStore` that shares the session FakeStore, so route tests need no database.
It keeps the PgQuizStore rules: the `last_seq` guard, one row per item, scores written once."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import UUID

from app.quiz.flow import RcQuestion
from app.quiz.store import ScoreRow, StoredAnswer
from tests.fakes import FakeStore


@dataclass
class FakeQuizStore:
    sessions: FakeStore
    rows: dict[UUID, list[StoredAnswer]] = field(default_factory=dict)
    scores: dict[UUID, list[ScoreRow]] = field(default_factory=dict)
    ideas: dict[UUID, str] = field(default_factory=dict)
    sets: dict[str, list[RcQuestion]] = field(default_factory=dict)
    saves: int = 0

    async def answers(self, session_id: UUID) -> list[StoredAnswer]:
        return sorted(self.rows.get(session_id, []), key=lambda a: a.client_seq)

    async def idea_career(self, session_id: UUID) -> str | None:
        return self.ideas.get(session_id)

    async def reality_set(self, career_id: str) -> list[RcQuestion]:
        return self.sets.get(career_id, [])

    async def save(
        self, session_id: UUID, now: datetime, answer: StoredAnswer, *, from_state: str,
        state: str, slot: str | None, scores: list[ScoreRow] | None,
    ) -> bool:  # fmt: skip
        row = self.sessions.rows[session_id]
        if row.last_seq != answer.client_seq - 1:
            return False
        self.sessions.rows[session_id] = replace(
            row, last_seq=answer.client_seq, state=state, current_slot=slot, last_activity_at=now
        )
        have = self.rows.setdefault(session_id, [])
        if all(a.item_id != answer.item_id for a in have):
            have.append(answer)
        if scores and session_id not in self.scores:
            self.scores[session_id] = scores
        self.saves += 1
        return True
