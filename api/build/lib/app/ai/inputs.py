"""The input check: what may go into a request to OpenRouter (ADR-0009, ADR-0002, §3).

Run on every input document before anything else (before the tracer, the budget and the row), so
refused input costs nothing and is never stored. Three rules:

1. **Free-text fields must be `MaskedText`.** `student_text`, every `student_questions` item and
   the `text` of a student turn in `recent_turns`. A plain `str` there is raw student text.
2. **No string anywhere may still hold a detail the masker hides** (a phone number, an e-mail ...),
   whatever key it sits under. This catches text that was masked and then rebuilt.
3. **No identifiers.** No key that names a session id, resume code, IP, token, cookie or trace
   ref, and the session's own UUID must not appear anywhere in the document.

A violation raises `UnmaskedTextError` / `ForbiddenInputError`: these are bugs in the caller, so
they are loud. The error message never includes the offending value.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final
from uuid import UUID

from app.safety.masker import UnmaskedTextError, contains_unmasked_detail, require_masked

FREE_TEXT_KEYS: Final = frozenset({"student_text", "student_questions"})
FORBIDDEN_KEYS: Final = frozenset(
    {
        "session_id",
        "session",
        "resume_code",
        "code_hash",
        "ip",
        "client_ip",
        "ip_address",
        "token",
        "cookie",
        "trace_ref",
        "user_id",
    }
)
_MAX_DEPTH = 8


class ForbiddenInputError(ValueError):
    """An identifier (session id, code, IP ...) is in an AI input document."""


def check_input(doc: Mapping[str, Any], *, session_id: UUID | None = None) -> None:
    banned = {str(session_id).lower(), session_id.hex} if session_id else set()
    _walk(doc, "$", banned, 0)


def _walk(value: Any, path: str, banned: set[str], depth: int) -> None:
    if depth > _MAX_DEPTH:
        raise ForbiddenInputError(f"ai input: nesting deeper than {_MAX_DEPTH} at {path}")
    if isinstance(value, Mapping):
        is_student_turn = value.get("role") == "student"
        for key, item in value.items():
            if not isinstance(key, str):
                raise ForbiddenInputError(f"ai input: non-string key at {path}")
            here = f"{path}.{key}"
            if key.lower() in FORBIDDEN_KEYS:
                raise ForbiddenInputError(f"ai input: identifier field {here} is not allowed")
            if key in FREE_TEXT_KEYS or (is_student_turn and key == "text"):
                _require_masked_tree(item, here)
            _walk(item, here, banned, depth + 1)
    elif isinstance(value, str):
        low = value.lower()
        if any(b in low for b in banned):
            raise ForbiddenInputError(f"ai input: the session id appears at {path}")
        if contains_unmasked_detail(value):
            raise UnmaskedTextError(f"ai input: {path} holds a detail the masker hides")
    elif isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        for i, item in enumerate(value):
            _walk(item, f"{path}[{i}]", banned, depth + 1)
    elif value is not None and not isinstance(value, bool | int | float):
        raise ForbiddenInputError(f"ai input: {path} is not JSON ({type(value).__name__})")


def _require_masked_tree(value: Any, path: str) -> None:
    if value is None:
        return
    if isinstance(value, str):
        require_masked(value, where=f"ai input {path}")
    elif isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        for i, item in enumerate(value):
            _require_masked_tree(item, f"{path}[{i}]")
    else:
        raise UnmaskedTextError(f"ai input {path}: free text must be MaskedText")


__all__ = ["ForbiddenInputError", "UnmaskedTextError", "check_input"]
