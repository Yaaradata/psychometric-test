#!/usr/bin/env bash
# Acceptance check for C8. Needs the app profile up (make up-app).
#  1. POST with the default Origin must NOT be rejected (no 403, no ORIGIN_REJECTED).
#  2. POST with a foreign Origin MUST get HTTP 403 with ORIGIN_REJECTED in the body.
set -euo pipefail
HOST="${WEB_BIND_HOST:-127.0.0.1}"
ORIGIN="${PUBLIC_ORIGIN:-http://localhost:3000}"
URL="http://${HOST}:3000/api/sessions"
b1=$(mktemp); b2=$(mktemp)
trap 'rm -f "$b1" "$b2"' EXIT

post() { curl -sS -o "$1" -w '%{http_code}' -X POST "$URL" -H "Origin: $2" -H 'Content-Type: application/json' -d '{}'; }

ok=$(post "$b1" "$ORIGIN")
echo "default Origin ${ORIGIN} -> HTTP ${ok}"
if [ "$ok" = 403 ] || grep -q ORIGIN_REJECTED "$b1"; then
  echo "FAIL: default Origin was rejected"; exit 1
fi

bad=$(post "$b2" "http://evil.example")
echo "foreign Origin -> HTTP ${bad}"
if [ "$bad" != 403 ] || ! grep -q ORIGIN_REJECTED "$b2"; then
  echo "FAIL: foreign Origin must get 403 ORIGIN_REJECTED"; exit 1
fi
echo "origin check OK"
