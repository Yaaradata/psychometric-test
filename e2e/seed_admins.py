"""Seeds two team accounts for the browser tests (e2e stack only): an editor and a fact checker.

Four-eyes approval needs two people, and the first-admin bootstrap makes only one. Runs inside the
api container (`docker compose exec -T api python /srv/e2e/seed_admins.py`). The shared password
comes from E2E_ADMIN_PASSWORD (random per CI run, never printed).
"""

import os
import sys

import psycopg

from app.admin import security

PEOPLE = [("e2e_editor", ["editor"]), ("e2e_checker", ["fact_checker"])]


def main() -> int:
    password = os.environ.get("E2E_ADMIN_PASSWORD", "")
    if problem := security.password_problem(password):
        print(problem, file=sys.stderr)
        return 1
    hashed = security.hash_password(password)
    url = os.environ["DATABASE_URL_ADMIN"].replace("postgresql+psycopg", "postgresql", 1)
    with psycopg.connect(url) as conn:
        for username, roles in PEOPLE:
            conn.execute(
                "INSERT INTO admin_user (username, password_hash, roles) SELECT %s, %s, %s "
                "WHERE NOT EXISTS (SELECT 1 FROM admin_user WHERE username = %s)",
                (username, hashed, roles, username),
            )
    print("seeded", ", ".join(u for u, _ in PEOPLE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
