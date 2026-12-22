"""First-admin bootstrap: `python -m app.admin.bootstrap` (ADR-0010, ADR-0008).

Creates the first account when `admin_user` is empty, and refuses otherwise. The username comes
from FIRST_ADMIN_USERNAME; the password is typed at a prompt (never an argument, an environment
variable or a file), twice, and must pass the password policy. Roles: admin, editor and
fact_checker, so one person can create the rest of the team; four-eyes approval still needs a
second fact checker, because the database refuses an approval by anyone who edited the draft.

Database: DATABASE_URL_ADMIN (role app_admin). Nothing secret is printed.
"""

from __future__ import annotations

import getpass
import os
import re
import sys

import psycopg
from psycopg.types.json import Jsonb

from app.admin import security
from app.db.dsn import libpq_url

_USERNAME = re.compile(r"^[a-z0-9_.-]{3,40}$")
FIRST_ROLES = ["admin", "editor", "fact_checker"]


class BootstrapError(Exception):
    pass


def create_first_admin(database_url: str, username: str, password: str) -> None:
    username = username.strip().lower()
    if not _USERNAME.match(username):
        raise BootstrapError(
            "FIRST_ADMIN_USERNAME must be 3 to 40 characters: a-z, 0-9, underscore, dot, hyphen."
        )
    if problem := security.password_problem(password):
        raise BootstrapError(problem)
    hashed = security.hash_password(password)
    with psycopg.connect(libpq_url(database_url)) as conn:
        conn.execute("LOCK TABLE admin_user IN SHARE ROW EXCLUSIVE MODE")
        if conn.execute(
            "SELECT count(*) FROM admin_user WHERE 'admin' = ANY(roles)"
        ).fetchone() != (0,):
            raise BootstrapError("An admin user already exists. Ask an admin to add you.")
        conn.execute(
            "INSERT INTO admin_user (username, password_hash, roles) VALUES (%s, %s, %s)",
            (username, hashed, FIRST_ROLES),
        )
        conn.execute(
            "INSERT INTO audit_log (actor, action, detail) VALUES (%s, 'user_create', %s)",
            ("system", Jsonb({"username": username, "via": "bootstrap"})),
        )


def main() -> int:
    url = os.environ.get("DATABASE_URL_ADMIN", "")
    username = os.environ.get("FIRST_ADMIN_USERNAME", "")
    if not url or not username:
        print("Set DATABASE_URL_ADMIN and FIRST_ADMIN_USERNAME first.", file=sys.stderr)
        return 1
    password = getpass.getpass("Password for the first admin: ")
    if password != getpass.getpass("Type it again: "):
        print("The two passwords differ. Nothing was created.", file=sys.stderr)
        return 1
    try:
        create_first_admin(url, username, password)
    except BootstrapError as e:
        print(str(e), file=sys.stderr)
        return 1
    except psycopg.Error as e:
        print(f"The database refused it: {type(e).__name__}", file=sys.stderr)
        return 1
    print(f"Created admin {username.strip().lower()!r}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
