"""Connection strings for the CLI tools that use psycopg directly.

DATABASE_URL_STUDENT / DATABASE_URL_ADMIN are SQLAlchemy URLs (`postgresql+psycopg://`).
libpq does not understand the `+psycopg` driver suffix, so the CLI tools strip it first.
"""

from __future__ import annotations

_PREFIXES = ("postgresql+psycopg://", "postgres+psycopg://")


def libpq_url(url: str) -> str:
    for prefix in _PREFIXES:
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix) :]
    return url
