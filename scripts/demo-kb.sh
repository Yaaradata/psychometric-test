#!/usr/bin/env bash
# LOCAL DEMO ONLY. Loads content/wave1 into the running compose stack and approves every row, so a
# student can reach the report. The rows are still AI-drafted: a real release needs a fact checker to
# approve them in the admin tool. Needs `make up-app` first. Never run this against production.
#
# It creates two demo admin accounts (demo_editor, demo_checker; the loader needs two different
# people) with the password in DEMO_ADMIN_PASSWORD (12+ characters). Nothing is printed but the result.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${DEMO_ADMIN_PASSWORD:?set DEMO_ADMIN_PASSWORD (12+ characters) first}"
COMPOSE="${COMPOSE:-docker compose}"
$COMPOSE --profile app exec -T -e E2E_ADMIN_PASSWORD="$DEMO_ADMIN_PASSWORD" api python - <<'PY'
import os, sys, psycopg
from app.admin import security
pw = os.environ["E2E_ADMIN_PASSWORD"]
if problem := security.password_problem(pw):
    sys.exit(problem)
hashed = security.hash_password(pw)
url = os.environ["DATABASE_URL_ADMIN"].replace("postgresql+psycopg", "postgresql", 1)
with psycopg.connect(url) as conn:
    for name, roles in (("demo_editor", ["editor"]), ("demo_checker", ["fact_checker"])):
        conn.execute(
            "INSERT INTO admin_user (username, password_hash, roles) SELECT %s, %s, %s "
            "WHERE NOT EXISTS (SELECT 1 FROM admin_user WHERE username = %s)",
            (name, hashed, roles, name),
        )
print("demo admins ready: demo_editor, demo_checker")
PY
$COMPOSE --profile app exec -T -e APP_ENV=dev api \
  python -m app.kb.load /srv/content/wave1 --release R1 --author demo_editor --approve-all-as demo_checker
echo "KB loaded and approved for the local demo."
