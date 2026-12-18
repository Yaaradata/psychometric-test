"""Alembic environment: plain SQL migrations in db/migrations/, no ORM metadata.

The owner connection string comes from DATABASE_URL (C1). It is never logged.
"""
import os
from alembic import context
from sqlalchemy import create_engine, pool

def _url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is not set (owner role connection string)")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, transaction_per_migration=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("offline mode is not supported; the SQL files in db/migrations/ are the offline form")
run_migrations_online()
