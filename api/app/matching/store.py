"""What the matcher reads and writes. `PgMatchStore` runs as `app_student`: SELECT on the
`kb_live_*` views and INSERT on `unmatched_idea_log` (no session id column exists there)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.safety.masker import MaskedText, require_masked


@dataclass(frozen=True)
class Alias:
    text: str
    career_ids: tuple[str, ...]  # in rank order


@dataclass(frozen=True)
class FuzzyHit:
    name: str
    career_ids: tuple[str, ...]
    similarity: float


class MatchStore(Protocol):
    async def live_careers(self) -> dict[str, str]:
        """Live career id -> title."""

    async def live_aliases(self) -> list[Alias]: ...

    async def fuzzy(self, norm: str, threshold: float, limit: int) -> list[FuzzyHit]:
        """pg_trgm: live titles and aliases with similarity >= threshold, best first."""

    async def log_unmatched(
        self, idea: MaskedText, stage: str | None, group: str | None
    ) -> None: ...


# Names are normalised the same way as in Python: lower case, punctuation to spaces. Text in
# brackets is dropped for the title side ('Doctor (MBBS)' -> 'doctor').
_FUZZY = text(
    """
    SELECT name, ids, sim FROM (
      SELECT n AS name, ids, similarity(n, :q) AS sim FROM (
        SELECT btrim(regexp_replace(regexp_replace(lower(c.title), '\\(.*?\\)', ' ', 'g'),
                                    '[\\W_]+', ' ', 'g')) AS n,
               ARRAY[c.id] AS ids FROM kb_live_careers c
        UNION ALL
        SELECT btrim(regexp_replace(lower(a.alias_text), '[\\W_]+', ' ', 'g')),
               a.maps_to_career_ids FROM kb_live_career_aliases a
      ) names
    ) scored
    WHERE sim >= :t
    ORDER BY sim DESC, name
    LIMIT :n
    """
)


class PgMatchStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def live_careers(self) -> dict[str, str]:
        async with self._engine.connect() as c:
            rows = await c.execute(text("SELECT id, title FROM kb_live_careers"))
            return {r[0]: r[1] for r in rows}

    async def live_aliases(self) -> list[Alias]:
        async with self._engine.connect() as c:
            rows = await c.execute(
                text("SELECT alias_text, maps_to_career_ids FROM kb_live_career_aliases")
            )
            return [Alias(r[0], tuple(r[1])) for r in rows]

    async def fuzzy(self, norm: str, threshold: float, limit: int) -> list[FuzzyHit]:
        async with self._engine.connect() as c:
            rows = await c.execute(_FUZZY, {"q": norm, "t": threshold, "n": limit})
            return [FuzzyHit(r[0], tuple(r[1]), float(r[2])) for r in rows]

    async def log_unmatched(self, idea: MaskedText, stage: str | None, group: str | None) -> None:
        require_masked(idea, where="unmatched_idea_log")
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO unmatched_idea_log (idea_text_masked, stage, group_code) "
                    "VALUES (:t, :s, :g)"
                ),
                {"t": str(idea)[:1000], "s": stage, "g": group},
            )
