"""In-memory `MatchStore`. `fuzzy` mimics pg_trgm (words padded with 2 spaces in front and 1
behind, similarity = shared / union of trigrams) so the unit tests need no database.

The SQL in `PgMatchStore` is the reference: it compares the whole title with (brackets) removed
and uses lower(). This fake compares the first name variant and folds Unicode. Same answers for
ASCII titles (test_pg_store.py checks the SQL when a database is available)."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.matching.store import Alias, FuzzyHit
from app.matching.text import name_variants, normalise
from app.safety.masker import MaskedText, require_masked


def trigrams(s: str) -> set[str]:
    out: set[str] = set()
    for w in s.split():
        p = f"  {w} "
        out |= {p[i : i + 3] for i in range(len(p) - 2)}
    return out


def similarity(a: str, b: str) -> float:
    ta, tb = trigrams(a), trigrams(b)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


@dataclass
class FakeMatchStore:
    careers: dict[str, str]  # live career id -> title
    aliases: list[Alias] = field(default_factory=list)
    unmatched: list[dict[str, str | None]] = field(default_factory=list)

    async def live_careers(self) -> dict[str, str]:
        return dict(self.careers)

    async def live_aliases(self) -> list[Alias]:
        return list(self.aliases)

    async def fuzzy(self, norm: str, threshold: float, limit: int) -> list[FuzzyHit]:
        hits: list[FuzzyHit] = []
        for cid, title in self.careers.items():
            n = name_variants(title)[0]
            hits.append(FuzzyHit(n, (cid,), similarity(n, norm)))
        for a in self.aliases:
            hits.append(
                FuzzyHit(normalise(a.text), a.career_ids, similarity(normalise(a.text), norm))
            )
        hits = [h for h in hits if h.similarity >= threshold]
        hits.sort(key=lambda h: (-h.similarity, h.name))
        return hits[:limit]

    async def log_unmatched(self, idea: MaskedText, stage: str | None, group: str | None) -> None:
        require_masked(idea, where="unmatched_idea_log")
        # Same columns as the table: no session id exists.
        self.unmatched.append({"idea_text_masked": str(idea), "stage": stage, "group_code": group})
