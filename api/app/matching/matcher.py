"""Career idea matcher (FR-19, FR-52, §6.2, ADR-0011).

Order: (1) a live career title or alias that appears in the idea text as a whole phrase, the
longest name wins ('veterinary doctor' beats 'doctor'); (2) pg_trgm similarity >= 0.45; (3) the
IDs the AI suggested, only if live (and, when a shortlist was sent, only if on it). At most 3 IDs.
No match at all writes one masked `unmatched_idea_log` row, never with a session id.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from opentelemetry import trace

from app.matching.store import Alias, FuzzyHit, MatchStore
from app.matching.text import contains_phrase, name_variants, normalise, strip_intro
from app.safety.masker import mask

MAX_IDS = 3
FUZZY_THRESHOLD = 0.45
FUZZY_POOL = 10

_tracer = trace.get_tracer("career-guide-api")

Kind = Literal["exact", "fuzzy", "ai", "none"]


@dataclass(frozen=True)
class MatchResult:
    career_ids: tuple[str, ...]
    kind: Kind
    via: str = ""  # the name that matched (a KB title or alias, never student text)

    @property
    def matched(self) -> bool:
        return bool(self.career_ids)


@dataclass(frozen=True)
class _Cand:
    name: str
    ids: tuple[str, ...]


class CareerMatcher:
    def __init__(self, store: MatchStore) -> None:
        self._store = store

    async def find(self, idea: str) -> MatchResult:
        """Code-only matching (steps 1 and 2). Does not log."""
        with _tracer.start_as_current_span("matching.find") as span:
            norm = normalise(idea)
            result = MatchResult((), "none")
            if norm:
                live = await self._store.live_careers()
                result = self._exact(norm, live, await self._store.live_aliases())
                if not result.matched:
                    result = await self._fuzzy(strip_intro(norm), live)
            span.set_attribute("matching.kind", result.kind)
            span.set_attribute("matching.count", len(result.career_ids))
            return result

    async def match(
        self,
        idea: str,
        *,
        suggested_ids: Iterable[str] = (),
        shortlist: Iterable[str] | None = None,
        stage: str | None = None,
        group: str | None = None,
    ) -> MatchResult:
        """Full flow: code first, then the AI's IDs (live only), else log as unmatched."""
        result = await self.find(idea)
        if not result.matched:
            result = await self.accept_suggested(suggested_ids, shortlist=shortlist)
        if not result.matched:
            await self.log_unmatched(idea, stage=stage, group=group)
        return result

    async def accept_suggested(
        self, suggested_ids: Iterable[str], *, shortlist: Iterable[str] | None = None
    ) -> MatchResult:
        """Off-list filtering: drop IDs that are not live, or not on the shortlist we sent."""
        with _tracer.start_as_current_span("matching.accept_suggested") as span:
            live = await self._store.live_careers()
            allowed = None if shortlist is None else set(shortlist)
            ids: list[str] = []
            dropped = 0
            for cid in suggested_ids:
                if cid in live and (allowed is None or cid in allowed) and cid not in ids:
                    ids.append(cid)
                else:
                    dropped += 1
            span.set_attribute("matching.dropped", dropped)
            out = tuple(ids[:MAX_IDS])
            return MatchResult(out, "ai" if out else "none")

    async def titles(self, ids: Iterable[str]) -> dict[str, str]:
        """Live titles for career IDs (the confirmation round's idea choices)."""
        live = await self._store.live_careers()
        return {i: live[i] for i in ids if i in live}

    async def log_unmatched(self, idea: str, *, stage: str | None, group: str | None) -> None:
        """One masked row. The table has no session column and none is passed."""
        with _tracer.start_as_current_span("matching.log_unmatched"):
            await self._store.log_unmatched(mask(idea), stage, group)

    # -- steps -------------------------------------------------------------------------

    def _exact(self, norm: str, live: dict[str, str], aliases: list[Alias]) -> MatchResult:
        cands: list[_Cand] = []
        for a in aliases:
            ids = tuple(i for i in a.career_ids if i in live)
            if not ids:
                continue
            for v in name_variants(a.text):
                if contains_phrase(norm, v):
                    cands.append(_Cand(v, ids))
        for cid, title in live.items():
            found = [v for v in name_variants(title) if contains_phrase(norm, v)]
            if found:
                cands.append(_Cand(max(found, key=len), (cid,)))
        if not cands:
            return MatchResult((), "none")
        longest = max(len(c.name) for c in cands)
        best = [c for c in cands if len(c.name) == longest]
        merged = _merge(best, live)
        return MatchResult(tuple(merged[:MAX_IDS]), "exact", best[0].name)

    async def _fuzzy(self, norm: str, live: dict[str, str]) -> MatchResult:
        hits = await self._store.fuzzy(norm, FUZZY_THRESHOLD, FUZZY_POOL)
        scored: list[tuple[float, FuzzyHit, tuple[str, ...]]] = []
        for h in hits:
            ids = tuple(i for i in h.career_ids if i in live)
            if ids and h.similarity >= FUZZY_THRESHOLD:
                scored.append((h.similarity, h, ids))
        if not scored:
            return MatchResult((), "none")
        # Top 3 distinct careers: best similarity first, then career title (never ID).
        scored.sort(key=lambda t: (-t[0], live[t[2][0]].casefold(), live[t[2][0]]))
        top: list[str] = []
        for _, _, hit_ids in scored:
            top.extend(i for i in hit_ids if i not in top)
        return MatchResult(tuple(top[:MAX_IDS]), "fuzzy", scored[0][1].name)


def _merge(cands: list[_Cand], live: dict[str, str]) -> list[str]:
    """One candidate keeps its rank order. Several equally long ones are merged and ordered by
    career title, never by ID."""
    distinct = list(dict.fromkeys(c.ids for c in cands))
    if len(distinct) == 1:
        return list(distinct[0])
    seen: list[str] = []
    for c in cands:
        for i in c.ids:
            if i not in seen:
                seen.append(i)
    return sorted(seen, key=lambda i: (live[i].casefold(), live[i]))
