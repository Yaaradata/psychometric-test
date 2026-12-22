#!/usr/bin/env bash
# Runs the db pytest suite against a throwaway postgres:16 on 127.0.0.1:55432.
set -euo pipefail
cd "$(dirname "$0")/../db"
PW=$(python3 -c 'import secrets;print(secrets.token_hex(12))')
docker rm -f careerdb-test >/dev/null 2>&1 || true
docker run -d --rm --name careerdb-test -e POSTGRES_PASSWORD="$PW" -p 127.0.0.1:55432:5432 postgres:16 >/dev/null
trap 'docker rm -f careerdb-test >/dev/null 2>&1 || true' EXIT
until docker exec careerdb-test pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
sleep 2
pip install -q -r requirements-dev.txt
TEST_DATABASE_URL="postgresql://postgres:${PW}@127.0.0.1:55432/postgres" python -m pytest "$@"
