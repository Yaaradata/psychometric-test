#!/usr/bin/env bash
# Create .env from .env.example if missing (mode 600) and fill EMPTY secrets with random values.
# Never prints a value. Re-running keeps anything already set.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
[ -f .env ] || cp .env.example .env
chmod 600 .env

rand() { python3 -c 'import secrets;print(secrets.token_hex(24))'; }
get() { sed -n "s/^$1=\([^ #]*\).*/\1/p" .env | head -1; }
set_if_empty() {
  if [ -z "$(get "$1")" ]; then
    sed -i "s|^$1=.*|$1=$2|" .env
  fi
}
for n in POSTGRES_PASSWORD RESUME_CODE_PEPPER RATE_LIMIT_KEY ADMIN_SESSION_SECRET; do
  set_if_empty "$n" "$(rand)"
done
# Role passwords are hex, so the URLs need no escaping.
OWNER_PW=$(get POSTGRES_PASSWORD)
set_if_empty DATABASE_URL "postgresql://careerguide:${OWNER_PW}@db:5432/careerguide"
set_if_empty DATABASE_URL_STUDENT "postgresql+psycopg://app_student:$(rand)@db:5432/careerguide"
set_if_empty DATABASE_URL_ADMIN "postgresql+psycopg://app_admin:$(rand)@db:5432/careerguide"
set_if_empty APP_ENV dev  # local stack: lets the migrate step seed approved wave1 (never set on a server)
set_if_empty REPORT_TEMPLATE_FALLBACK true  # local stack: the KB loader has no report sheet yet
echo ".env ready (secrets filled where empty; OPENROUTER_API_KEY or ANTHROPIC_API_KEY is yours to paste; ANTHROPIC_API_KEY stays empty)."
