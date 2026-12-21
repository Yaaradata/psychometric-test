"""The masker (FR-51, §11.3, ADR-0009, threat model §5.1 / SEC-10).

`mask(text)` replaces personal details a student types anyway with `[hidden]` and returns a
`MaskedText`. It runs before every AI call, log write and store. `MaskedText` is the token the
AI gateway, the turn repository, the log tables and the logger check: use `require_masked()` at
those boundaries. A plain `str` (raw student text) is refused there.

Order (ADR-0009): the text is folded first (NFKC, zero-width characters removed, digits to ASCII:
Tamil, Devanagari, full-width, circled, superscript, Arabic-Indic ...), then:
e-mails (incl. `name [at] gmail [dot] com` and `name at gmail dot com`); URLs with a
query string and social/contact URLs; `@handles`; Indian phone numbers; any run of 6 or more
digits, also when separated by single spaces, dots or dashes.

Known gaps (accepted for test data, threat model §5.1): numbers written as words, mixed
letters/digits such as `9876five43210`, names, schools, addresses.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Final

from app.safety.textnorm import fold as _fold

MASKER_VERSION: Final = "masker@1.0"
HIDDEN: Final = "[hidden]"


class MaskedText(str):
    """Text that has been through `mask()`. Only `mask()` creates one.

    Any string operation that builds a new string (`+`, `.format`, slicing ...) returns a plain
    `str` again, so changed text has to be masked again before it crosses a boundary.
    """

    __slots__ = ()
    masker_version: Final[str] = MASKER_VERSION

    def __new__(cls, value: str, *, _token: object = None) -> MaskedText:
        if _token is not _MINT:
            raise TypeError("MaskedText can only be created by safety.mask()")
        return super().__new__(cls, value)

    # copy / deepcopy / pickle (so `dataclasses.asdict(Screened)` works). The value is immutable,
    # so copies are the object itself. Unpickling re-runs `mask()`: pickled bytes cannot be used
    # to mint a token for raw text (`mask` is idempotent on text that is already masked).
    def __copy__(self) -> MaskedText:
        return self

    def __deepcopy__(self, memo: dict[int, object]) -> MaskedText:
        return self

    def __reduce__(self) -> tuple[Callable[[str], MaskedText], tuple[str]]:
        return (_restore, (str(self),))


_MINT: Final = object()


def _restore(value: str) -> MaskedText:
    return mask(value)


class UnmaskedTextError(TypeError):
    """Raw text reached a boundary that only accepts `MaskedText`."""


def require_masked(value: object, *, where: str) -> MaskedText:
    """The boundary check. Call it in the AI gateway, the turn repository, the log tables."""
    if isinstance(value, MaskedText):
        return value
    # Never include the value itself in the message (it may hold the very details we hide).
    raise UnmaskedTextError(f"{where}: free text must be MaskedText (call safety.mask first)")


_LOCAL = r"[A-Za-z0-9._%+\-]{1,64}"
_DOMAIN = r"[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})*\.[A-Za-z]{2,24}"
_AT_WORD = r"(?:\s*[\[\(\{<]\s*at\s*[\]\)\}>]\s*|\s+at\s+)"
_DOT_WORD = r"(?:\s*[\[\(\{<]\s*dot\s*[\]\)\}>]\s*|\s+dot\s+|\.)"
_MAIL_HOSTS = (
    r"(?:gmail|googlemail|yahoo|ymail|hotmail|outlook|live|rediffmail|rediff|icloud|proton|"
    r"protonmail|aol|zoho)"
)

_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    # 1. e-mails, plain, also with spaces around the @ ("asha @ gmail.com")
    re.compile(rf"(?<![A-Za-z0-9._%+\-]){_LOCAL}\s{{0,3}}@\s{{0,3}}{_DOMAIN}"),
    # 1a. anything else shaped like name@word (a cut-off or TLD-less address): over-mask
    re.compile(rf"(?<![A-Za-z0-9._%+\-]){_LOCAL}@[A-Za-z0-9\-]{{1,63}}"),
    # 1b. e-mails written out: "asha [at] gmail [dot] com", "asha at gmail dot com"
    re.compile(
        rf"(?<![A-Za-z0-9._%+\-]){_LOCAL}{_AT_WORD}{_MAIL_HOSTS}(?:{_DOT_WORD}[A-Za-z]{{2,10}}){{1,2}}\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?<![A-Za-z0-9._%+\-]){_LOCAL}\s*[\[\(\{{<]\s*at\s*[\]\)\}}>]\s*[A-Za-z0-9\-]{{1,63}}"
        rf"(?:{_DOT_WORD}[A-Za-z]{{2,10}}){{1,2}}\b",
        re.IGNORECASE,
    ),
    # 2. social / contact URLs, and any URL with a query string
    re.compile(
        r"(?:https?://)?(?:www\.|m\.)?(?:instagram\.com|instagr\.am|youtube\.com|youtu\.be|"
        r"facebook\.com|fb\.com|fb\.me|wa\.me|api\.whatsapp\.com|chat\.whatsapp\.com|t\.me|"
        r"telegram\.me|twitter\.com|x\.com|snapchat\.com|linkedin\.com|threads\.net|"
        r"sharechat\.com|moj\.app)/\S*",
        re.IGNORECASE,
    ),
    re.compile(r"(?:https?://|www\.)\S*\?\S*", re.IGNORECASE),
    # 3. @handles (after e-mails, so the domain part of an e-mail is already gone)
    re.compile(r"(?<![A-Za-z0-9._%+\-])@[A-Za-z0-9_](?:[A-Za-z0-9_.]{0,28}[A-Za-z0-9_])?"),
    # 4. Indian phone numbers: +91 / 91 / 0 prefix, 10 digits from 6-9, up to 3 separators of
    #    space . , / - ( ) between any two digits ("98765  43210", "98765 / 43210", "98765, 43210")
    re.compile(
        r"(?<![0-9])(?:\(?(?:\+|00)?0?91\)?[\s.\-]*|0)?[6-9](?:[\s.,/\-()]{0,3}\d){9}(?![0-9])"
    ),
    # 5. any run of 6 or more digits, also with single spaces, dots or dashes between them
    re.compile(r"(?<![0-9])\+?\d(?:[ .\-]?\d){5,}(?![0-9])"),
)


def mask(text: str) -> MaskedText:
    """Mask personal details. Idempotent: `mask(mask(t)) == mask(t)`."""
    if isinstance(text, MaskedText):
        return text
    if not isinstance(text, str):
        raise TypeError("mask() takes str")
    out = _fold(text)
    for rx in _PATTERNS:
        out = rx.sub(HIDDEN, out)
    return MaskedText(out, _token=_MINT)


def contains_unmasked_detail(text: str) -> bool:
    """True if `mask()` would change the text. For tests and defensive checks on stored data."""
    return str(mask(text)) != _fold(text)
