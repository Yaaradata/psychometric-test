"""Redacting JSON logger (C9). One JSON line per request, replacing the uvicorn access log.

Never logged: bodies, query strings, cookies, auth headers, codes, tokens, raw IPs. As a second
lock, every message passes through `scrub`: the safety masker (`app.safety.masker.mask`, ADR-0009)
and then this module's own e-mail / phone patterns, all replaced with `[hidden]`.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

from app.safety.masker import HIDDEN, mask

_EMAIL = re.compile(r"[^\s@/=&?\"']{1,64}@[^\s@/=&?\"']{1,255}")
_PHONE = re.compile(r"(?<![A-Za-z0-9])\+?\d[\d\s().-]{7,}\d")

ACCESS_LOGGER = "app.access"
ERROR_LOGGER = "app.error"


# ISO dates / timestamps and UUIDs are not phone numbers: they appear in log paths and fields and
# are kept as they are (SEC-S5). They are swapped for one private-use character each while the
# patterns run, then put back.
_KEEP = re.compile(
    r"(?<![0-9A-Za-z-])(?:"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
    r")(?![0-9A-Za-z-])",
    re.IGNORECASE,
)
_HAS_PUA = re.compile("[\ue000-\uf8ff]")
_PUA = 0xE000
_MAX_KEEP = 0x1900  # up to U+F8FF (private use area); more than this are left to the patterns


def scrub(text: str) -> str:
    kept: list[str] = []

    def _stash(m: re.Match[str]) -> str:
        if len(kept) >= _MAX_KEEP:
            return m.group(0)
        kept.append(m.group(0))
        return chr(_PUA + len(kept) - 1)

    text = str(text)
    if "-" in text and not _HAS_PUA.search(text):
        text = _KEEP.sub(_stash, text)
    out = _PHONE.sub(HIDDEN, _EMAIL.sub(HIDDEN, str(mask(text))))
    if kept:
        out = "".join(
            kept[ord(ch) - _PUA] if _PUA <= ord(ch) < _PUA + len(kept) else ch for ch in out
        )
    return out


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": scrub(record.getMessage()),
        }
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            out.update(fields)
        if record.exc_info and record.exc_info[0] is not None:
            # Type only: no traceback (frames can hold locals/bodies) and no exception text.
            out["exc_type"] = record.exc_info[0].__name__
        return json.dumps(out, separators=(",", ":"))


class _StdoutHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Writes to whatever `sys.stdout` is at emit time (container stdout; capturable in tests)."""

    def __init__(self) -> None:
        super().__init__()

    @property
    def stream(self) -> Any:
        return sys.stdout

    @stream.setter
    def stream(self, _value: Any) -> None:
        pass


def configure_logging() -> None:
    handler = _StdoutHandler()
    handler.setFormatter(JsonFormatter())
    for name in (ACCESS_LOGGER, ERROR_LOGGER):
        log = logging.getLogger(name)
        log.handlers[:] = [handler]
        log.setLevel(logging.INFO)
        log.propagate = False
    # The uvicorn access log prints paths with query strings: off. Also run uvicorn with
    # `--no-access-log` (docs/architecture.md section 6).
    uv = logging.getLogger("uvicorn.access")
    uv.handlers.clear()
    uv.disabled = True
