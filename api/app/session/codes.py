"""Resume code and session token primitives (ADR-0006).

The code is 6 characters from a look-alike-free alphabet (no I, L, O, 0, 1), made with
`secrets`. Only `HMAC-SHA256(RESUME_CODE_PEPPER, code)` is stored. The token is 32 random bytes,
base64url; only `sha256(token)` is stored. Neither raw value is ever logged.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 6
_CODE_RE = re.compile(f"^[{ALPHABET}]{{{CODE_LENGTH}}}$")


def generate_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def normalize_code(raw: str) -> str:
    """Case-insensitive on input: upper-case and drop spaces/dashes before validating."""
    return "".join(raw.split()).replace("-", "").upper()


def is_valid_code(code: str) -> bool:
    return _CODE_RE.match(code) is not None


def hash_code(pepper: str, code: str) -> bytes:
    return hmac.new(pepper.encode(), code.encode(), hashlib.sha256).digest()


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
