"""Output guardrails (§11.1, GD-6, ai-call-design §4 step 3 and §7 job checks).

Every string shown to the student passes these checks before it is shown; any violation makes the
caller retry once and then fall back (standard wording / "I don't have that information yet" /
template report). Pure functions, no I/O. KB data (banned phrases, exam names, titles, container
IDs) is passed in.

- `banned_hits`: the prototype's `bannedHits` (whole-phrase, case-insensitive, curly quotes folded),
  also insensitive to runs of spaces (ai-call-design §4).
- `number_violations`: no dates or years, no ₹ / Rs / INR, no %, no digits next to marks / rank /
  cut-off / salary / fee / lakh / crore / percentile, no college names, no URLs, no HTML or
  markdown links.
- `kb_id_violations` / `kb_title_violations`: `ids_used` ⊆ container, and every KB title or alias
  found in the text belongs to the container.
- word / character budget.
- the exam dates line: `insert_exam_dates_line` adds it after every sentence that names an exam;
  `exam_line_violations` checks it (run after insertion).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache

EXAM_DATES_LINE = "Check the official website for this year's dates."
_EXAM_LINE_CORE = "check the official website for this year's dates"


@dataclass(frozen=True, slots=True)
class Violation:
    # banned_phrase | number | college | link | kb_id | kb_title | words | chars | exam_line
    code: str
    detail: str  # the matched phrase / ID; never the whole text

    def __str__(self) -> str:
        return f"{self.code}:{self.detail}"


# ---------------------------------------------------------------- banned phrases


def _fold(text: str) -> str:
    t = str(text).lower().replace("’", "'").replace("`", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", t)


@lru_cache(maxsize=64)
def _banned_rx(phrase: str) -> re.Pattern[str]:
    return re.compile(r"(^|[^a-z0-9])" + re.escape(_fold(phrase).strip()) + r"([^a-z0-9]|$)")


def banned_hits(text: str, phrases: Iterable[str]) -> list[str]:
    """The banned phrases (KB `banned_phrases`) found in `text`, in KB order."""
    t = _fold(text)
    return [p for p in phrases if p.strip() and _banned_rx(p).search(t)]


# ---------------------------------------------------------------- numbers, colleges, links

_MONTHS = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
)
_NUMBER_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("year", re.compile(r"\b(?:19|20)\d{2}\b")),
    ("date", re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTHS}\b", re.I)),
    ("date", re.compile(rf"\b{_MONTHS}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b", re.I)),
    ("date", re.compile(r"\b\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4}\b")),
    ("money", re.compile(r"[₹$€£]")),
    ("money", re.compile(r"\b(?:rs|inr)\.?\s*\d", re.I)),
    ("money", re.compile(r"\binr\b", re.I)),
    ("money", re.compile(r"\d[\d,.]*\s*(?:k|l|cr|lpa|lakhs?|crores?)\b", re.I)),
    ("percent", re.compile(r"%|\bper ?cent\b", re.I)),
    (
        "marks",
        re.compile(
            r"\d[\d,.]*\s*(?:/\s*\d+\s*)?(?:marks?|ranks?|percentile|cut-?offs?|salary|salaries|"
            r"fees?|lakhs?|crores?|seats?)\b",
            re.I,
        ),
    ),
    (
        "marks",
        re.compile(
            r"\b(?:marks?|rank|ranks|percentile|cut-?offs?|salary|fees?|score)\s*"
            r"(?:of|is|was|:|=|above|below|around|over|under|near|about)?\s*\d",
            re.I,
        ),
    ),
)

# From the prototype's report rule (run_tests.js §3) plus well-known Tamil Nadu / national names.
DEFAULT_COLLEGE_NAMES: tuple[str, ...] = (
    "IIT",
    "IITs",
    "NIT",
    "NITs",
    "IIM",
    "IIMs",
    "IISER",
    "AIIMS",
    "JIPMER",
    "BITS Pilani",
    "Loyola",
    "PSG",
    "SRM",
    "VIT",
    "SASTRA",
    "Anna University",
    "Madras Christian College",
    "Christian Medical College",
    "CMC Vellore",
    "Madras Medical College",
    "Presidency College",
    "Stella Maris",
    "Amrita",
    "Sathyabama",
    "Kalasalingam",
)

_LINK_RULES: tuple[re.Pattern[str], ...] = (
    re.compile(r"https?://|www\.", re.I),
    re.compile(r"\b[a-z0-9\-]+\.(?:com|in|org|net|edu|gov|ac\.in|nic\.in|co\.in|io)\b", re.I),
    re.compile(r"<\s*/?\s*[a-z][^>]*>", re.I),
    re.compile(r"\[[^\]]*\]\([^)]*\)"),
)


@lru_cache(maxsize=8)
def _college_rx(names: tuple[str, ...]) -> re.Pattern[str] | None:
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<![A-Za-z0-9])(?:{alts})(?![A-Za-z0-9])")


def number_violations(
    text: str, *, college_names: Sequence[str] = DEFAULT_COLLEGE_NAMES
) -> list[Violation]:
    out: list[Violation] = []
    for code, rx in _NUMBER_RULES:
        m = rx.search(text)
        if m:
            out.append(Violation("number", f"{code}:{m.group(0).strip()}"))
    crx = _college_rx(tuple(college_names))
    if crx is not None:
        m = crx.search(text)
        if m:
            out.append(Violation("college", m.group(0)))
    for rx in _LINK_RULES:
        m = rx.search(text)
        if m:
            out.append(Violation("link", m.group(0)[:40]))
            break
    return out


# ---------------------------------------------------------------- KB IDs and titles


def kb_id_violations(ids_used: Iterable[str], allowed_ids: Collection[str]) -> list[Violation]:
    return [Violation("kb_id", i) for i in ids_used if i not in allowed_ids]


def _title_rx(title: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(title)}(?![A-Za-z0-9])", re.I)


def kb_title_violations(
    text: str, title_index: Mapping[str, str], container_ids: Collection[str]
) -> list[Violation]:
    """`title_index` maps every live KB title and alias (careers, courses, exams, skills) to its ID.

    A title in the text whose ID is not in the container is a violation. Longer titles are matched
    first and their span is blanked, so "Company secretary" does not also count as "Secretary".
    """
    out: list[Violation] = []
    remaining = text
    for title in sorted(title_index, key=len, reverse=True):
        if not title.strip():
            continue
        rx = _title_rx(title)
        if rx.search(remaining):
            kid = title_index[title]
            if kid not in container_ids:
                out.append(Violation("kb_title", f"{kid}:{title}"))
            remaining = rx.sub(lambda m: " " * len(m.group(0)), remaining)
    return out


# ---------------------------------------------------------------- budgets

_WORD = re.compile(r"[A-Za-z0-9஀-௿]+(?:['’\-][A-Za-z0-9஀-௿]+)*")


def word_count(text: str) -> int:
    return len(_WORD.findall(text))


# ---------------------------------------------------------------- exam dates line

_SENTENCE = re.compile(r"[^.!?]*(?:[.!?]+|$)")


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE.findall(text) if s.strip()]


@lru_cache(maxsize=8)
def _exam_rx(names: tuple[str, ...]) -> re.Pattern[str] | None:
    names = tuple(n for n in names if n.strip())
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    # Case-sensitive: exam names are acronyms ("CAT" the exam, not "cat").
    return re.compile(rf"(?<![A-Za-z0-9])(?:{alts})(?![A-Za-z0-9])")


def _is_exam_line(sentence: str) -> bool:
    return _fold(sentence).strip().rstrip(".").strip() == _EXAM_LINE_CORE


def insert_exam_dates_line(text: str, exam_names: Sequence[str]) -> str:
    """After every sentence that names an exam, make sure the next sentence is the dates line."""
    rx = _exam_rx(tuple(exam_names))
    if rx is None or not rx.search(text):
        return text
    sents = _sentences(text)
    out: list[str] = []
    for i, s in enumerate(sents):
        out.append(s.strip())
        if _is_exam_line(s) or not rx.search(s):
            continue
        nxt = sents[i + 1] if i + 1 < len(sents) else ""
        if not _is_exam_line(nxt):
            if not re.search(r"[.!?]$", out[-1]):
                out[-1] += "."
            out.append(EXAM_DATES_LINE)
    return " ".join(out)


def exam_line_violations(text: str, exam_names: Sequence[str]) -> list[Violation]:
    rx = _exam_rx(tuple(exam_names))
    if rx is None:
        return []
    sents = _sentences(text)
    out: list[Violation] = []
    for i, s in enumerate(sents):
        if _is_exam_line(s):
            continue
        m = rx.search(s)
        if m and not (i + 1 < len(sents) and _is_exam_line(sents[i + 1])):
            out.append(Violation("exam_line", m.group(0)))
    return out


# ---------------------------------------------------------------- all together


@dataclass(frozen=True, slots=True)
class GuardrailRules:
    """KB-driven inputs for one check. Build once per KB snapshot and reuse."""

    banned_phrases: tuple[str, ...]
    exam_names: tuple[str, ...] = ()
    college_names: tuple[str, ...] = DEFAULT_COLLEGE_NAMES
    title_index: Mapping[str, str] = field(default_factory=dict)


def check_output(
    text: str,
    rules: GuardrailRules,
    *,
    max_words: int | None = None,
    max_chars: int | None = None,
    ids_used: Iterable[str] = (),
    container_ids: Collection[str] | None = None,
) -> list[Violation]:
    """Every check on one student-facing string. Empty list = safe to show.

    Run `insert_exam_dates_line` first when the text may name exams (report, student answers):
    the exam-line check here runs on the text as given.
    """
    v: list[Violation] = [
        Violation("banned_phrase", p) for p in banned_hits(text, rules.banned_phrases)
    ]
    v += number_violations(text, college_names=rules.college_names)
    if max_words is not None and (n := word_count(text)) > max_words:
        v.append(Violation("words", f"{n}>{max_words}"))
    if max_chars is not None and len(text) > max_chars:
        v.append(Violation("chars", f"{len(text)}>{max_chars}"))
    if container_ids is not None:
        v += kb_id_violations(ids_used, container_ids)
        if rules.title_index:
            v += kb_title_violations(text, rules.title_index, container_ids)
    v += exam_line_violations(text, rules.exam_names)
    return v


def safe_or_none(
    text: str,
    rules: GuardrailRules,
    *,
    max_words: int | None = None,
    max_chars: int | None = None,
) -> str | None:
    """AC-68 helper: the text if it passes every check, else None (the caller uses its fallback)."""
    bad = check_output(text, rules, max_words=max_words, max_chars=max_chars)
    return None if bad else text
