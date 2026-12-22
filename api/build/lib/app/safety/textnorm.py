"""Unicode folding shared by the masker, the distress check and the output guardrails (SEC-M1).

`fold()` is the first step of `mask()`, `check_output()` and (with accent stripping on top)
`distress.normalise()`: NFKC (fancy fonts, full-width, circled and superscript digits, `＠` → `@`),
then remove format characters (category `Cf`: zero-width space / joiner, soft hyphen, BOM, bidi
marks), then map every other Unicode decimal digit (Tamil, Devanagari, Arabic-Indic ...) to ASCII.
"""

from __future__ import annotations

import unicodedata


def ascii_digits(text: str) -> str:
    """Map every Unicode decimal digit (category Nd) to its ASCII digit. Nothing else changes."""
    if text.isascii():
        return text
    out = []
    for ch in text:
        if not ch.isascii() and unicodedata.category(ch) == "Nd":
            out.append(str(unicodedata.decimal(ch)))
        else:
            out.append(ch)
    return "".join(out)


def strip_format_chars(text: str) -> str:
    if text.isascii():
        return text
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def fold(text: str) -> str:
    """NFKC, then drop `Cf` characters, then ASCII digits. Idempotent."""
    if text.isascii():
        return text
    return ascii_digits(strip_format_chars(unicodedata.normalize("NFKC", text)))


def strip_latin_accents(text: str) -> str:
    """`kíll` → `kill`. Only Latin letters are decomposed: Tamil vowel signs are combining marks
    too and must stay."""
    if text.isascii():
        return text
    out = []
    for ch in text:
        if ch.isascii() or not ("À" <= ch <= "ɏ" or "Ḁ" <= ch <= "ỿ"):
            out.append(ch)
        else:
            out.append(
                "".join(
                    c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c)
                )
            )
    return "".join(out)
