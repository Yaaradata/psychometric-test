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

from app.safety import masker
from app.safety.textnorm import fold

EXAM_DATES_LINE = "Check the official website for this year's dates."
_EXAM_LINE_CORE = "check the official website for this year's dates"


@dataclass(frozen=True, slots=True)
class Violation:
    # banned_phrase | number | college | link | personal_detail | kb_id | kb_title
    # | kb_check_skipped | words | chars | exam_line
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
    # the plain substring test first: most phrases are absent, and it is much cheaper than the regex
    return [p for p in phrases if p.strip() and _fold(p).strip() in t and _banned_rx(p).search(t)]


# ---------------------------------------------------------------- numbers, colleges, links

# "may" is also a common verb ("Students in Class 12 may apply"). It counts as a month only when
# written "May" / "MAY" next to a day or year number, or capitalised in the middle of a sentence
# (see `_MAY_RULES`). The other month names are always months.
_MONTHS = (
    r"(?:january|february|march|april|june|july|august|september|october|november|december|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
)
_MAY = r"(?-i:May|MAY)"
_MAY_RULES: tuple[re.Pattern[str], ...] = (
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MAY}\b", re.I),
    re.compile(rf"\b{_MAY}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b", re.I),
    # capitalised in the middle of a sentence: "in May", "by May."
    re.compile(r"[A-Za-z0-9,;:)]\s+May\b"),
)
_NUMBER_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("year", re.compile(r"\b(?:19|20)\d{2}\b")),
    ("date", re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTHS}\b", re.I)),
    ("date", re.compile(rf"\b{_MONTHS}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b", re.I)),
    *(("date", rx) for rx in _MAY_RULES),
    ("date", re.compile(r"\b\d{1,2}\s*[/.\-]\s*\d{1,2}\s*[/.\-]\s*\d{2,4}\b")),
    ("money", re.compile(r"[₹$€£]")),
    ("money", re.compile(r"\b(?:rs|inr)\.?\s*\d", re.I)),
    ("money", re.compile(r"\binr\b", re.I)),
    # `(?<![\d,.])`: start only at the beginning of a number, so a long digit run is scanned once
    # (a run of 10K digits took ~6 s without it, SEC-S2)
    ("money", re.compile(r"(?<![\d,.])\d[\d,.]*\s*(?:k|l|cr|lpa|lakhs?|crores?)\b", re.I)),
    ("percent", re.compile(r"%|\bper ?cent\b", re.I)),
    (
        "marks",
        re.compile(
            r"(?<![\d,.])\d[\d,.]*\s*(?:/\s*\d+\s*)?(?:marks?|ranks?|percentile|cut-?offs?|salary|salaries|"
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

# A label of 2+ characters before the top-level domain: "B.Com" / "M.Com" (degrees) are not
# domains, "nta.ac.in" and "careers.ai" are. `domain.tld/` is a link for any top-level domain.
_TLDS = (
    r"com|in|org|net|edu|gov|ac|co|io|ai|app|dev|info|biz|xyz|online|site|tech|store|link|page|"
    r"gl|cc|tv|ly"
)
_LINK_RULES: tuple[re.Pattern[str], ...] = (
    re.compile(r"https?://|ftp://|www\.", re.I),
    re.compile(r"\b(?:javascript|vbscript)\s*:|\bdata:[a-z]+/", re.I),
    # bare domain with a common top-level domain: nta.ac.in, careers.ai
    re.compile(rf"(?<![A-Za-z0-9\-])[a-z0-9\-]{{2,}}\.(?:{_TLDS})\b", re.I),
    # any `domain.tld/`: t.me/..., wa.me/..., example.xyz/...
    re.compile(r"(?<![A-Za-z0-9\-])[a-z0-9\-]{2,}\.[a-z]{2,24}/", re.I),
    # one-letter hosts of well-known short links (B.Com and M.Com stay allowed)
    re.compile(r"(?<![A-Za-z0-9\-])(?:t\.me/|x\.com\b)", re.I),
    re.compile(r"<\s*/?\s*[a-z][^>]*>", re.I),
    re.compile(r"\[[^\]]*\]\([^)]*\)"),
)


@lru_cache(maxsize=8)
def _college_rx(names: tuple[str, ...]) -> re.Pattern[str] | None:
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<![A-Za-z0-9])(?:{alts})(?![A-Za-z0-9])")


def _blank_names(text: str, names: Iterable[str]) -> str:
    """Replace every whole-word, case-insensitive occurrence of one of `names` with spaces
    (longest first, so a long title is blanked before a shorter one inside it)."""
    for n in sorted({x for x in names if x.strip()}, key=len, reverse=True):
        rx = re.compile(rf"(?<![A-Za-z0-9]){re.escape(n)}(?![A-Za-z0-9])", re.I)
        text = rx.sub(lambda m: " " * len(m.group(0)), text)
    return text


def number_violations(
    text: str,
    *,
    college_names: Sequence[str] = DEFAULT_COLLEGE_NAMES,
    kb_names: Iterable[str] = (),
) -> list[Violation]:
    """`kb_names` (KB exam names, titles and approved KB phrases) are blanked before the college
    check only: "IISER Aptitude Test" and "MBA at IIMs" are KB text, not an ad for a college."""
    out: list[Violation] = []
    for code, rx in _NUMBER_RULES:
        m = rx.search(text)
        if m:
            out.append(Violation("number", f"{code}:{m.group(0).strip()}"))
    crx = _college_rx(tuple(college_names))
    if crx is not None:
        m = crx.search(_blank_names(text, kb_names))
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

# A full stop ends a sentence only when white space or the end follows it: "B.Com" stays whole.
_BOUNDARY = re.compile(r"[.!?]+(?=\s|$)")


def _sentences(text: str) -> list[str]:
    out: list[str] = []
    start = 0
    for m in _BOUNDARY.finditer(text):
        out.append(text[start : m.end()])
        start = m.end()
    out.append(text[start:])
    return [s for s in out if s.strip()]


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
    # Approved text often already ends with the line. Once every exam sentence has its own, a copy
    # that follows some other sentence only repeats it.
    return " ".join(
        s for i, s in enumerate(out) if not (_is_exam_line(s) and i and not rx.search(out[i - 1]))
    )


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
    # Approved KB phrases that name a college on purpose (an exam's `used_for`: "MBA at IIMs").
    # Blanked before the college check, like exam names and titles.
    kb_phrases: tuple[str, ...] = ()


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

    The text is folded first (NFKC, zero-width characters removed, digits to ASCII), so fancy
    fonts, full-width `５０％` and Tamil-digit years are seen as what they are. If a length budget
    is exceeded the function returns at once with only the budget violations (the other regexes
    never see an oversized input).

    `container_ids` is the set of KB IDs the AI was given for this job. With `None` the KB-ID and
    KB-title checks cannot run, and a `kb_check_skipped` violation says so: a caller that really
    has no container (no KB facts in the string) has to pass `container_ids=()` on purpose.
    """
    text = fold(text)
    budget: list[Violation] = []
    if max_chars is not None and len(text) > max_chars:
        budget.append(Violation("chars", f"{len(text)}>{max_chars}"))
    if max_words is not None and (n := word_count(text)) > max_words:
        budget.append(Violation("words", f"{n}>{max_words}"))
    if budget:
        return budget
    v: list[Violation] = [
        Violation("banned_phrase", p) for p in banned_hits(text, rules.banned_phrases)
    ]
    v += number_violations(
        text,
        college_names=rules.college_names,
        kb_names=(*rules.exam_names, *rules.title_index, *rules.kb_phrases),
    )
    if masker.contains_unmasked_detail(text):
        v.append(Violation("personal_detail", "phone, e-mail, handle or long digit run"))
    if container_ids is None:
        v.append(Violation("kb_check_skipped", "container_ids not given"))
    else:
        v += kb_id_violations(ids_used, container_ids)
        if rules.title_index:
            v += kb_title_violations(text, rules.title_index, container_ids)
    v += exam_line_violations(text, rules.exam_names)
    return v


def safe_or_none(
    text: str,
    rules: GuardrailRules,
    *,
    container_ids: Collection[str] | None,
    ids_used: Iterable[str] = (),
    max_words: int | None = None,
    max_chars: int | None = None,
) -> str | None:
    """AC-68 helper: the text if it passes every check, else None (the caller uses its fallback).

    `container_ids` has no default: see `check_output`."""
    bad = check_output(
        text,
        rules,
        max_words=max_words,
        max_chars=max_chars,
        ids_used=ids_used,
        container_ids=container_ids,
    )
    return None if bad else text
