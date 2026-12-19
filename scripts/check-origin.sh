#!/usr/bin/env bash
# Acceptance check: a browser-style POST with the default Origin is not rejected with ORIGIN_REJECTED.
# Needs the app profile up (make up-app). Uses the Origin the compose default sets for PUBLIC_ORIGIN.
set -euo pipefail
HOST="${WEB_BIND_HOST:-127.0.0.1}"
ORIGIN="${PUBLIC_ORIGIN:-http://localhost:3000}"
out=$(curl -sS -o /tmp/origin.body -w '%{http_code}' -X POST "http://${HOST}:3000/api/sessions" \
  -H "Origin: ${ORIGIN}" -H 'Content-Type: application/json' -d '{}')
echo "POST /api/sessions with Origin ${ORIGIN} -> HTTP ${out}"
if grep -q ORIGIN_REJECTED /tmp/origin.body; then echo "FAIL: ORIGIN_REJECTED"; exit 1; fi
bad=$(curl -sS -o /tmp/origin2.body -w '%{http_code}' -X POST "http://${HOST}:3000/api/sessions" \
  -H 'Origin: http://evil.example' -H 'Content-Type: application/json' -d '{}')
echo "POST with a foreign Origin -> HTTP ${bad} (expected 403 ORIGIN_REJECTED)"
