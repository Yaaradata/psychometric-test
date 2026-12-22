#!/usr/bin/env bash
# Prepare a fresh Linux VM over SSH: Docker + compose plugin, app user, checkout, .env skeleton.
# It does NOT start the stack and does NOT touch PostgreSQL. Run only after the owner's go-ahead.
#
#   VM_HOST=<host> VM_USER=<ssh user> SSH_KEY=<path to key file> [REPO_URL=...] [REF=main] \
#     deploy/vm/setup-vm.sh [--dry-run]
#
# Values come from the environment (company secrets); nothing is printed or stored by this script.
set -euo pipefail

DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
: "${VM_HOST:?set VM_HOST (placeholder until the owner provides it)}"
: "${VM_USER:?set VM_USER}"
: "${SSH_KEY:?set SSH_KEY (path to the private key file)}"
REPO_URL="${REPO_URL:-https://github.com/Yaaradata/psychometric-test.git}"
REF="${REF:-main}"
APP_DIR="${APP_DIR:-/opt/careerguide}"

SSH=(ssh -i "$SSH_KEY" -o StrictHostKeyChecking=accept-new -o BatchMode=yes "$VM_USER@$VM_HOST")

remote() { # script on stdin; set -e inside
  if [ "$DRY" = 1 ]; then echo "--- would run on $VM_HOST:"; cat; else "${SSH[@]}" "bash -se" ; fi
}

remote <<REMOTE
set -euo pipefail
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo systemctl enable --now docker
docker compose version | grep -E 'v?2\.(2[4-9]|[3-9][0-9])|v?[3-9]\.' >/dev/null \
  || { echo "Docker Compose >= 2.24 required"; exit 1; }
sudo mkdir -p "$APP_DIR" && sudo chown "\$USER" "$APP_DIR"
if [ ! -d "$APP_DIR/.git" ]; then git clone "$REPO_URL" "$APP_DIR"; fi
cd "$APP_DIR" && git fetch origin && git checkout "$REF" && git pull --ff-only origin "$REF" || true
if [ ! -f .env ]; then
  umask 077; cp deploy/vm/env.vm.example .env
  echo ".env skeleton created: fill the <PLACEHOLDERS> by hand, then follow docs/runbook-vm.md"
fi
REMOTE
echo "VM prepared (stack not started)."
