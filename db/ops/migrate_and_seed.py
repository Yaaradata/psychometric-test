"""One-shot step for docker compose: migrate, give the runtime roles a login, seed.

Reads DATABASE_URL (owner), DATABASE_URL_STUDENT, DATABASE_URL_ADMIN, KB_SEED.
Never prints a URL or a password.
"""
import os
import subprocess
import sys
import time
from urllib.parse import unquote, urlsplit

import psycopg
from psycopg import sql


def plain(url: str) -> str:
    for p in ("postgresql+psycopg://", "postgres://"):
        if url.startswith(p):
            return "postgresql://" + url[len(p):]
    return url


def wait_for_db(url: str) -> None:
    for _ in range(60):
        try:
            psycopg.connect(plain(url), connect_timeout=3).close()
            return
        except psycopg.OperationalError:
            time.sleep(2)
    sys.exit("database did not become ready")


def set_role_login(owner: str, role: str, url: str) -> None:
    parts = urlsplit(url)
    if parts.username != role or not parts.password:
        sys.exit(f"{role}: the URL must use user {role} with a password")
    with psycopg.connect(plain(owner), autocommit=True) as conn:
        conn.execute(
            sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(unquote(parts.password))
            )
        )
    print(f"role {role}: login enabled")


def seed(owner: str) -> None:
    mode = os.environ.get("KB_SEED", "dev")
    if mode == "none":
        print("KB_SEED=none: nothing loaded")
        return
    if mode != "dev":
        sys.exit("KB_SEED must be 'dev' or 'none' (the approved-KB loader is not merged yet)")
    with psycopg.connect(plain(owner)) as conn:
        n = conn.execute("SELECT count(*) FROM careers").fetchone()[0]
    if n:
        print("careers already present: dev seed skipped")
        return
    subprocess.run(
        ["psql", plain(owner), "-v", "ON_ERROR_STOP=1", "-q", "-f", "/work/db/seed/dev_seed.sql"],
        check=True,
    )
    print("dev seed loaded (draft rows only; students see nothing until rows are approved)")


def main() -> None:
    owner = os.environ["DATABASE_URL"]
    wait_for_db(owner)
    subprocess.run(["alembic", "-c", "/work/db/alembic.ini", "upgrade", "head"], check=True, cwd="/work/db")
    set_role_login(owner, "app_student", os.environ["DATABASE_URL_STUDENT"])
    set_role_login(owner, "app_admin", os.environ["DATABASE_URL_ADMIN"])
    seed(owner)
    print("migrate: done")


if __name__ == "__main__":
    main()
