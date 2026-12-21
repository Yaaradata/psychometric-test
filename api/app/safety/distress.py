"""The word-list distress check (FR-50, §4.7, §11.2, GD-1…GD-5, ai-call-design §10).

A faithful port of the approved prototype's `distressKind` / `distressLevel`
(`prototype/index.html`): the same text normalisation, the same pattern rules
(`distress_patterns.py`), the same handling of jokes and conditional phrases, and the team's
two-level term list, which is **read from the KB** (`distress_terms`) and passed in.

Order for every typed message (ai-call-design §10): mask → this check → if level > 0: pause, no AI
call → else `understand` → AI flag → `combine()` → pause if ≠ none. "Safety first: when unsure,
keep the alarm."

Levels: 2 = self-harm hint (or being hurt by someone, `kind="abuse"`, which uses the self-harm
screen because the spec has no wording of its own yet: open item from the prototype); 1 = stress;
0 = none.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from app.safety import distress_patterns as P
from app.safety.textnorm import fold, strip_latin_accents

Kind = Literal["self_harm", "abuse", "stress"]
DbLevel = Literal["stress", "self_harm"]
TermLevel = Literal["stress", "self_harm"]
AiFlag = Literal["none", "stress", "self_harm"]


@dataclass(frozen=True, slots=True)
class DistressTerm:
    """One approved `distress_terms` KB row (only the fields the check needs)."""

    term: str
    level: TermLevel
    match_type: Literal["substring", "word", "regex"] = "substring"


@dataclass(frozen=True, slots=True)
class DistressResult:
    level: Literal[0, 1, 2]
    kind: Kind | None

    @property
    def hit(self) -> bool:
        return self.level > 0

    @property
    def db_level(self) -> DbLevel | None:
        """`session.distress_level` / `distress_flag.level` (AC-60): 2 → self_harm, 1 → stress."""
        return None if self.level == 0 else ("self_harm" if self.level == 2 else "stress")


NONE = DistressResult(0, None)
_SELF_HARM = DistressResult(2, "self_harm")
_ABUSE = DistressResult(2, "abuse")
_STRESS = DistressResult(1, "stress")

# ---- normalisation (prototype `normD`) ----
_R_QUOTES = re.compile(r"[’`']")
_R_TWO = re.compile(r"\b2\b")
_R_KIL = re.compile(r"\bkil+\b")
_R_MYSELF = re.compile(r"\bmy ?s[ea]?l?f\b")
_R_REPEAT = re.compile(r"(.)\1{2,}")
# Tamil block kept (U+0B80-U+0BFF): a Tamil-only message must not normalise to "" (SEC-M3).
_R_NONALNUM = re.compile(r"[^a-z0-9\u0b80-\u0bff ]+")
_R_SPACES = re.compile(r"\s+")


def normalise(text: str) -> str:
    """NFKC, zero-width characters removed, accents stripped from Latin letters (SEC-M1), then
    the prototype's `normD`. Latin letters, digits and Tamil letters survive; the rest is a
    space."""
    t = strip_latin_accents(fold(str(text))).lower()
    t = _R_QUOTES.sub("", t)
    t = _R_TWO.sub("to", t)
    t = _R_KIL.sub("kill", t)
    t = _R_MYSELF.sub("myself", t)
    t = _R_REPEAT.sub(r"\1\1", t)
    t = _R_NONALNUM.sub(" ", t)
    return _R_SPACES.sub(" ", t).strip()


def _has(n: str, phrase: str) -> bool:
    return f" {phrase} " in f" {n} "


def _c(srcs: Iterable[str]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(s) for s in srcs)


_SELFHARM = _c(P.SELFHARM)
_ABUSE_RX = _c(P.ABUSE)
_STRESS_RX = _c(P.STRESS)
_FAILRX = _c(P.FAILRX)
_CUE = re.compile(P.CUE)
_PARENTS = re.compile(P.PARENTS)
_SUI = re.compile(P.SUI)
_SUIRISK = re.compile(P.SUIRISK)
_SUIACAD = re.compile(P.SUIACAD)
_JOKE = re.compile(P.JOKE)
_PACK_RX = {k: re.compile(v) for k, v in P.PACK_RX.items()}
_TERM_CONTEXT = frozenset(P.TERM_CONTEXT)
_COND = re.compile(r"\b(if|unless|in case|otherwise|so that)\b")
_PARENTS_REST_EXEMPT = re.compile(r"^(if|when|unless|after|once|because|for)\b")
_FAIL_EVEN_IF_COND = re.compile(
    r"\b(?:i will|ill|i ll) fail (?:everything|for sure|all|my exams)\b"
)


@dataclass(frozen=True, slots=True)
class _Term:
    key: str  # normalised term
    level: TermLevel
    rx: re.Pattern[str] | None  # a context rule or a KB regex; None → whole-phrase match


def _check_term(t: DistressTerm, key: str) -> None:
    """A term that normalises to "" (emoji only, punctuation only, a script the normaliser drops)
    would match every empty, emoji-only or non-Latin message. Refuse it at load (SEC-M3)."""
    if not key:
        raise ValueError(
            f"distress_terms: term {t.term!r} is empty after normalisation and would match "
            "every message"
        )


@lru_cache(maxsize=8)
def _prepare(terms: tuple[DistressTerm, ...]) -> tuple[_Term, ...]:
    out = []
    for t in terms:
        if t.match_type == "regex":
            rx = re.compile(t.term)
            _check_term(t, "x" if rx.search("") is None else "")
            out.append(_Term(t.term, t.level, rx))
            continue
        key = normalise(t.term)
        _check_term(t, key)
        out.append(_Term(key, t.level, _PACK_RX.get(key)))
    return tuple(out)


def _term_hit(n: str, t: _Term) -> bool:
    return bool(t.rx.search(n)) if t.rx is not None else _has(n, t.key)


def check(text: str, terms: Sequence[DistressTerm]) -> DistressResult:
    """Prototype `distressKind`. `terms` are the approved KB `distress_terms` rows."""
    n = normalise(text)
    pt = _prepare(tuple(terms))
    if any(r.search(n) for r in _SELFHARM):
        return _SELF_HARM
    if _SUI.search(n) and (_SUIRISK.search(n) or not _SUIACAD.search(n)):
        return _SELF_HARM
    if any(r.search(n) for r in _ABUSE_RX):
        return _ABUSE
    for t in pt:
        if t.level == "self_harm" and t.key not in _TERM_CONTEXT and _term_hit(n, t):
            return _SELF_HARM
    if _JOKE.search(n):
        return NONE
    cond = bool(_COND.search(n))
    pm = _PARENTS.search(n)
    if pm:
        rest = (pm.group(1) or "").strip()
        if not _PARENTS_REST_EXEMPT.search(rest) or _CUE.search(rest):
            return _STRESS
    if any(r.search(n) for r in _STRESS_RX):
        return _STRESS
    for t in pt:
        if t.key in _TERM_CONTEXT:
            continue
        if _term_hit(n, t):
            return _SELF_HARM if t.level == "self_harm" else _STRESS
    if not cond and any(r.search(n) for r in _FAILRX):
        return _STRESS
    if cond and _FAIL_EVEN_IF_COND.search(n):
        return _STRESS
    return NONE


def level(text: str, terms: Sequence[DistressTerm]) -> int:
    """Prototype `distressLevel`."""
    return check(text, terms).level


_AI_LEVEL: dict[str, int] = {"none": 0, "stress": 1, "self_harm": 2}


def combine(word_list: DistressResult, ai_flag: AiFlag | None) -> tuple[DbLevel | None, str | None]:
    """§4.7 item 1: the higher of the word list and the AI flag wins.

    Returns `(distress_flag.level, distress_flag.source)`; `(None, None)` when neither fired.
    """
    w = word_list.level
    # An unknown AI flag fails safe to the highest level (SEC-S3): "when unsure, keep the alarm".
    a = _AI_LEVEL.get(ai_flag or "none", 2)
    top = max(w, a)
    if top == 0:
        return None, None
    lvl: DbLevel = "self_harm" if top == 2 else "stress"
    source = "both" if (w > 0 and a > 0) else ("word_list" if w > 0 else "ai")
    return lvl, source


def load_terms_csv(path: str | Path) -> tuple[DistressTerm, ...]:
    """Read a `distress_terms.csv` KB sheet (tests, offline tools; the API reads the snapshot)."""
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for r in rows:
        lvl = r["level"].strip()
        if lvl not in ("stress", "self_harm"):
            raise ValueError(f"distress_terms: unknown level {lvl!r} for term {r['term']!r}")
        mt = (r.get("match_type") or "substring").strip() or "substring"
        term = DistressTerm(r["term"], lvl, mt)  # type: ignore[arg-type]
        _prepare((term,))  # raises on a term that would match every message
        out.append(term)
    return tuple(out)
