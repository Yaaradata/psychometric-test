"""One-shot step for docker compose: migrate, give the runtime roles a login, seed.

Reads DATABASE_URL (owner), DATABASE_URL_STUDENT, DATABASE_URL_ADMIN, KB_SEED, APP_ENV.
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


DEV_ENVS = ("dev", "test")
# Same placeholder hash as db/seed/dev_seed.sql: these two accounts cannot log in.
PLACEHOLDER_HASH = "$argon2id$v=19$m=65536,t=3,p=4$ZGV2LW9ubHk$bm90LWEtcmVhbC1oYXNoLWRldi1sZWFkZXI"
WAVE1_USERS = (("dev_editor", ["editor"]), ("dev_checker_a", ["fact_checker"]))
WAVE1_DIR = os.environ.get("KB_WAVE1_DIR", "/work/content/wave1")


def seed_mode() -> str:
    """KB_SEED, default `wave1` under APP_ENV dev/test and `none` otherwise."""
    mode = os.environ.get("KB_SEED") or ""
    if not mode:
        mode = "wave1" if os.environ.get("APP_ENV", "prod") in DEV_ENVS else "none"
    return mode


def seed_wave1(owner: str) -> None:
    """Dev/test only: load content/wave1 and approve it (owner decision, 22 Dec 2026).

    Production approval goes through the admin tool. Refuses before writing anything unless
    APP_ENV is dev or test. Re-running is a no-op (the loader skips unchanged rows).
    """
    env = os.environ.get("APP_ENV", "prod")
    if env not in DEV_ENVS:
        sys.exit(
            f"KB_SEED=wave1 is refused when APP_ENV={env}: it approves the KB without a fact "
            "checker. Set APP_ENV=dev or test for a local stack; approve in the admin tool otherwise."
        )
    with psycopg.connect(plain(owner)) as conn:
        for name, roles in WAVE1_USERS:
            conn.execute(
                "INSERT INTO admin_user (username, password_hash, roles) SELECT %s, %s, %s "
                "WHERE NOT EXISTS (SELECT 1 FROM admin_user WHERE lower(username) = %s)",
                (name, PLACEHOLDER_HASH, roles, name),
            )
    subprocess.run(
        [sys.executable, "-m", "app.kb.load", WAVE1_DIR, "--release", "R1",
         "--author", WAVE1_USERS[0][0], "--approve-all-as", WAVE1_USERS[1][0]],
        check=True,
        env=dict(os.environ, APP_ENV=env),
    )
    print("wave1 seed: content/wave1 loaded and approved as dev_checker_a (dev/test only)")


def seed(owner: str) -> None:
    mode = seed_mode()
    if mode == "none":
        print("KB_SEED=none: nothing loaded")
        return
    if mode == "wave1":
        seed_wave1(owner)
        return
    if mode != "dev":
        sys.exit("KB_SEED must be 'wave1', 'dev' or 'none'")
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
