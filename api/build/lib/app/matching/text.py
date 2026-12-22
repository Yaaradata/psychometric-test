"""Idea-text normalising and name variants (ADR-0011 step 1). Pure functions."""

from __future__ import annotations

import re

from app.safety.textnorm import fold

_NON_WORD = re.compile(r"[\W_]+")
_PARENS = re.compile(r"\(.*?\)")
_INTRO = re.compile(
    r"^.*?\b(?:want to (?:be|become)|wanna be|become|dream of being|aim to be|to be)"
    r"\s+(?:a |an |the )?",
)
MIN_NAME_LEN = 3  # shorter names ("ca", "ai") match too many sentences as a phrase


def normalise(text: str) -> str:
    """Lower case, punctuation to spaces, spaces collapsed. Unicode letters are kept."""
    return _NON_WORD.sub(" ", fold(text).casefold()).strip()


def strip_intro(norm: str) -> str:
    """'i want to be a vet' -> 'vet'. Used before the fuzzy step only."""
    out = _INTRO.sub("", norm, count=1).strip()
    return out or norm


def name_variants(name: str) -> list[str]:
    """Matchable forms of one career title or alias text, normalised and de-duplicated.

    'Doctor (MBBS)' -> ['doctor', 'mbbs']; 'IAS / IPS officer' -> ['ias', 'ips officer'].
    A title like 'Electronics and communication engineer' is kept whole.
    """
    low = name.casefold()
    out: list[str] = []
    for part in low.split("/"):
        for form in (_PARENS.sub(" ", part), *_PARENS.findall(part)):
            v = normalise(form.strip("() "))
            if len(v) >= MIN_NAME_LEN and v not in out:
                out.append(v)
    return out


def contains_phrase(norm: str, phrase: str) -> bool:
    """Whole-word phrase test on normalised text."""
    return f" {phrase} " in f" {norm} "
