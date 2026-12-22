"""Admin passwords, session tokens and CSRF tokens (ADR-0010, threat model C2/C8).

* Passwords: argon2id (argon2-cffi defaults), at least 12 characters, not on the bundled list.
* Session token: 32 random bytes. The cookie carries `token.signature` (HMAC with
  ADMIN_SESSION_SECRET) so a forged cookie is refused before any database lookup; the database
  keeps only sha256(token).
* CSRF: a second random token, stored as sha256. Double-submit: the `X-CSRF-Token` header must
  equal the `cg_csrf` cookie and match the stored hash.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256

_HASHER = PasswordHasher()  # argon2id; m=64 MiB, t=3, p=4 in current argon2-cffi

# A small bundled list of passwords people really use; matched case-insensitively.
_COMMON = frozenset(
    p.lower()
    for p in (
        "password1234", "password12345", "passw0rd1234", "123456789012", "1234567890123",
        "qwertyuiop12", "qwertyuiopas", "qwerty123456", "iloveyou1234", "welcome12345",
        "administrator", "adminadmin12", "admin1234567", "letmein12345", "changeme1234",
        "abcd12345678", "abcdefghijkl", "111111111111", "000000000000", "p@ssw0rd1234",
        "yaaralabs1234", "careerguide12", "career12345", "chennai12345", "tamilnadu123",
    )
)  # fmt: skip


def password_problem(password: str) -> str | None:
    """Why the password is refused (plain English, no value in it), or None when it is fine."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Use at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"Use at most {MAX_PASSWORD_LENGTH} characters."
    if password.lower() in _COMMON or len(set(password)) < 4:
        return "That password is too common. Pick something else."
    return None


def hash_password(password: str) -> str:
    return _HASHER.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    try:
        return _HASHER.verify(stored_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    return _HASHER.check_needs_rehash(stored_hash)


# Verified against when the username is unknown, so a miss costs the same time as a wrong password.
_DUMMY_HASH = _HASHER.hash("not-a-real-password")


def verify_dummy(password: str) -> None:
    verify_password(_DUMMY_HASH, password)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def sha256(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def _sig(secret: str, token: str) -> str:
    mac = hmac.new(secret.encode(), b"cg_admin:" + token.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:18]).decode().rstrip("=")


def sign(secret: str, token: str) -> str:
    return f"{token}.{_sig(secret, token)}"


def unsign(secret: str, cookie: str) -> str | None:
    token, _, sig = cookie.rpartition(".")
    if not token or not hmac.compare_digest(sig, _sig(secret, token)):
        return None
    return token


def csrf_matches(header: str | None, cookie: str | None, stored_hash: bytes) -> bool:
    if not header or not cookie:
        return False
    return hmac.compare_digest(header, cookie) and hmac.compare_digest(sha256(header), stored_hash)


def limiter_key(rate_limit_key: str, username: str, ip: str) -> bytes:
    """Domain-separated HMAC for the admin login bucket (ADR-0010). No raw IP is stored."""
    msg = f"rl-user-ip:{username.lower()}|{ip}".encode()
    return hmac.new(rate_limit_key.encode(), msg, hashlib.sha256).digest()
