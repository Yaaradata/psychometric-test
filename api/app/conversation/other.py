""" "Other" follow-ups (spec §6.2 C2 "Other", SC-1; prototype `otherFlow`, `matchGroup`,
`nearestGroups`; run_tests.js §4e).

After a student taps "Other" on the 12th group, a degree, exams or worries, or "Got a seat" on
admission, a text box with Skip opens. Nothing here calls AI:

* 12th group: the written rules (`match_group`) give one group, offered as "That sounds like X. Is
  that right?" Yes / No. When no rule fires, `nearest_groups` offers the 1 or 2 groups that share
  the most named subjects, plus "None of these". The group never changes without a tap (P1).
  "No" / "None of these" keep `other` with the words.
* Exams, worries, degree and seat: the words are kept (masked, ≤ 120 characters).

Distress terms are checked on the typed words before this module sees them (controller.answer).
Words with a banned phrase are not kept, so they can't be repeated back on the confirmation card
or in the report.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Final

GROUP_SLOT: Final = "education.group"
DEGREE_SLOT: Final = "education.degree"
ADMISSION_SLOT: Final = "admission.status"
SEAT: Final = "got_seat"
OTHER: Final = "other"
MAX_WORDS_CHARS: Final = 120
TEXT_SUFFIX: Final = ".other"
"""The Other text box is a step of its own; its `slot` is `<slot>.other` (`worries.other`)."""

ASK: Final[Mapping[str, str]] = {
    GROUP_SLOT: "What did you study in 12th? Type your group or main subjects.",
    DEGREE_SLOT: "Which degree and main subject are you doing? Type it.",
    "exams.planned": "Which exam?",
    "exams.written": "Which exam?",
    "worries": "What is it?",
    ADMISSION_SLOT: "Which course did you get a seat in? Type the course.",
}
"""Slots with a text box after "Other" (or "Got a seat"), with the prototype's wording."""


def opens_text(slot: str, value: object) -> bool:
    """True when this saved value asks for the student's own words."""
    if slot not in ASK:
        return False
    if slot == ADMISSION_SLOT:
        return value == SEAT
    if isinstance(value, list):
        return OTHER in value
    return value == OTHER


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", str(text).lower())).strip()


def _has(n: str, pattern: str) -> bool:
    return re.search(rf" ({pattern}) ", n) is not None


_SUBJECT_WORDS: Final = (
    "business maths|business mathematics|maths|math|mathematics|physics|phy|chemistry|chem|"
    "biology|bio|botany|zoology|computer science|computer applications?|computer sci|comp sci|"
    "computer|cs|accountancy|accounts|accounting|commerce|economics|eco|history|geography|"
    "political science"
)
_NEGATED: Final = re.compile(
    r"\b(?:no|not|non|without|except|minus|(?:did not|didn t|don t|do not) (?:take|study|have))"
    rf" (?P<subjects>(?:{_SUBJECT_WORDS})(?: (?:or|nor) (?:{_SUBJECT_WORDS}))*)\b"
)


def split_negated(n: str) -> tuple[str, str]:
    """`(text, left out)` for normalised words: "biology no maths" → ("biology", "maths"). A
    subject the student says they did NOT study must never count as one they did."""
    left_out = " ".join(m["subjects"] for m in _NEGATED.finditer(n))
    return re.sub(r"\s+", " ", _NEGATED.sub(" ", n)).strip(), left_out


_VOCATIONAL = (
    "vocational|voc|iti|nursing|agriculture|agri|agricultural|accounting and auditing|auditing|"
    "office management|textile|textiles|electrical|automobile|mechanical|polytechnic|diploma|"
    "health care|dairy"
)
_COMMERCE = (
    "accountancy|accounts|accounting|commerce|commercial|business studies|business maths|b com|bcom"
)
_ARTS = (
    "arts|humanities|history|geography|political science|pure arts|tamil literature|sociology|"
    "psychology"
)


def match_group(text: str) -> str | None:
    """The written rules: one group code, or None when unsure. Port of the prototype's
    `matchGroup` (same order, same words), plus "no maths" / "without maths"."""
    n, left_out = split_negated(norm(text))
    no_maths = "maths" in _subjects_in(left_out)
    n = re.sub(r"\bp\s?c\s?m\s?b\b", " physics chemistry maths biology ", n)
    n = re.sub(r"\bp\s?c\s?m\s?c\b", " physics chemistry maths computer science ", n)
    n = re.sub(r"\bp\s?c\s?b\b", " physics chemistry biology ", n)
    n = f" {n} "
    maths = _has(n, "maths|math|mathematics")
    cs = _has(
        n, "computer science|computer sci|comp sci|computer|cs|information technology|informatics"
    )
    cs = cs and not _has(n, "computer applications?")
    phy = _has(n, "physics|phy")
    chem = _has(n, "chemistry|chem")
    bio_n = sum(1 for w in ("biology", "bio", "botany", "zoology") if f" {w} " in n)
    bio = bio_n > 0
    if _has(n, _VOCATIONAL):
        return "vocational"
    if _has(n, _COMMERCE):
        return "commerce"
    if no_maths and bio:
        return "pure_sci_bio"  # "biology with computer science, no maths"
    if no_maths and cs:
        return None  # the only Computer Science group has Maths
    if cs and not bio:
        return "maths_cs"
    if cs and bio:
        return None
    if maths and bio:
        return "maths_bio"
    if _has(n, "pure science|pure sci|bio science|biology group|bio group") and not maths:
        return "pure_sci_bio"
    if not maths and bio and (bio_n >= 2 or phy or chem):
        return "pure_sci_bio"
    if _has(n, _ARTS) and not maths and not bio:
        return "arts"
    return None


_NEAR_SUBJECTS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("maths_bio", ("physics", "chemistry", "maths", "biology")),
    ("maths_cs", ("physics", "chemistry", "maths", "computer science")),
    ("pure_sci_bio", ("physics", "chemistry", "botany", "zoology", "biology")),
    (
        "commerce",
        ("accountancy", "commerce", "economics", "business maths", "computer applications"),
    ),
    ("arts", ("history", "geography", "economics", "political science")),
)
_NEAR_RX: Final[Mapping[str, str]] = {
    "physics": "physics|phy",
    "chemistry": "chemistry|chem",
    "maths": "maths|math|mathematics",
    "biology": "biology|bio",
    "botany": "botany",
    "zoology": "zoology",
    "computer science": "computer science|computer sci|comp sci|computer(?! applications?)|cs",
    "accountancy": "accountancy|accounts|accounting",
    "commerce": "commerce",
    "economics": "economics|eco",
    "business maths": "business (?:maths|mathematics)",
    "computer applications": "computer applications?",
    "history": "history",
    "geography": "geography",
    "political science": "political science",
}


def _subjects_in(n: str) -> set[str]:
    """Plain subject names (keys of `_NEAR_RX`) found in normalised words."""
    n = f" {n} "
    found = {s for s, rx in _NEAR_RX.items() if _has(n, rx)}
    if "business maths" in found and not _has(
        re.sub(_NEAR_RX["business maths"], " ", n), _NEAR_RX["maths"]
    ):
        found.discard("maths")
    return found


def pick_subjects(text: str, known: Sequence[str]) -> tuple[list[str], list[str]]:
    """`(studied, left out)`: the `known` subject names the student's own words name, and those
    they say they did not study. "No maths" also leaves out Business Maths and Basic Maths."""
    n, out = split_negated(norm(text))
    yes, no = _subjects_in(n), _subjects_in(out)
    studied, left_out = [], []
    for name in known:
        key = norm(name)
        if key in no or ("maths" in no and key.endswith(" maths")):
            left_out.append(name)
        elif key in yes or (key not in _NEAR_RX and key and _has(f" {n} ", re.escape(key))):
            studied.append(name)
    return studied, left_out


def nearest_groups(text: str) -> list[str]:
    """When no rule fires: the group(s) sharing the most named subjects (at least 2). One clear
    winner, or a tie of 2; a wider tie offers nothing. Never picks by itself: the student taps.
    A group with a subject the student says they did not study is never offered."""
    n, out = split_negated(norm(text))
    n = " " + re.sub(r"\bp\s?c\s?m\b", " physics chemistry maths ", n) + " "
    left_out = _subjects_in(out)
    scores = [
        (g, sum(1 for s in subs if _has(n, _NEAR_RX[s])))
        for g, subs in _NEAR_SUBJECTS
        if not left_out & set(subs)
    ]
    best = max((s for _, s in scores), default=0)
    if best < 2:
        return []
    top = [g for g, s in scores if s == best]
    return top if len(top) <= 2 else []


# Student-facing lines (prototype `otherFlow`).
SOUNDS_LIKE: Final = "That sounds like {group}. Is that right?"
NEAREST_ONE: Final = "I could not match that exactly. The nearest group is {a}. Is that yours?"
NEAREST_TWO: Final = (
    "I could not match that exactly. The nearest groups are {a} and {b}. Is one of these yours?"
)
KEEP_OTHER: Final = "Okay. I will keep it as Other, with your words."
KEPT_GROUP_WORDS: Final = (
    "Thanks. I will keep it as Other, with your words, and show them in your report."
)
NOTED: Final = "Thanks. I have noted it."
KEPT_AS_IS: Final = "Thanks. I will keep it as it is."
YES: Final = "Yes"
NO: Final = "No"
NONE_OF_THESE: Final = "None of these"
