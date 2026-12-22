"""Domain-separated rate-limit keys (ADR-0010, threat model C13).

`key_hash = HMAC-SHA256(RATE_LIMIT_KEY, "<domain>:" + value)`. The domain prefix means the same
IP gives different hashes for different purposes, and `RATE_LIMIT_KEY` is never the resume-code
pepper. Raw IPs and usernames are used in memory only; the table stores the 32-byte digest.
"""

from __future__ import annotations

import hashlib
import hmac

IP_DOMAIN = "rl-ip:"
USER_IP_DOMAIN = "rl-user-ip:"
GLOBAL_DOMAIN = "rl-global"
UNKNOWN_IP = "unknown"  # no usable client IP: one shared bucket, so it fails closed


def _hmac(secret: str, message: str) -> bytes:
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).digest()


def ip_key(secret: str, ip: str | None) -> bytes:
    return _hmac(secret, IP_DOMAIN + (ip or UNKNOWN_IP))


def user_ip_key(secret: str, username: str, ip: str | None) -> bytes:
    return _hmac(secret, f"{USER_IP_DOMAIN}{username.strip().lower()}|{ip or UNKNOWN_IP}")


def global_key(secret: str) -> bytes:
    return _hmac(secret, GLOBAL_DOMAIN)
