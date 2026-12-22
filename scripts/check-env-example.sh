#!/usr/bin/env bash
# Fails if .env.example holds any value, a non-name line, or misses a name from the compose file/architecture §12.
set -euo pipefail
cd "$(dirname "$0")/.."
f=.env.example
bad=$(grep -vE '^\s*(#.*)?$' "$f" | grep -vE '^[A-Z][A-Z0-9_]*=\s*(#.*)?$' || true)
if [ -n "$bad" ]; then
  echo "ERROR: .env.example must hold names only. Offending lines (names shown, values hidden):"
  echo "$bad" | sed 's/=.*/=<value hidden>/'
  exit 1
fi
# Every ${NAME...} used in docker-compose.yml must be listed.
missing=0
for n in $(grep -oE '\$\{[A-Z][A-Z0-9_]*' docker-compose.yml | tr -d '${' | sort -u); do
  grep -qE "^$n=" "$f" || { echo "ERROR: $n is used in docker-compose.yml but missing from $f"; missing=1; }
done
# Every name in architecture §12 table must be listed.
for n in $(sed -n '/^## 12\./,$p' docs/architecture.md | grep -oE '^\| `[A-Z][A-Z0-9_]*`(, `[A-Z][A-Z0-9_]*`)*' | grep -oE '[A-Z][A-Z0-9_]+' | sort -u); do
  grep -qE "^$n=" "$f" || { echo "ERROR: $n is in architecture section 12 but missing from $f"; missing=1; }
done
[ "$missing" = 0 ] && echo ".env.example OK: names only, complete."
exit $missing
