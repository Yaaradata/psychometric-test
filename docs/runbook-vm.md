# Runbook: VM deploy against an existing PostgreSQL (prep only)

Status: **prepared, not executed.** Nothing here runs until the owner supplies the VM and
PostgreSQL details and says go. Secrets are referred to by name; never paste values into
tickets, logs or commits.

## Inputs the owner must provide
| Placeholder | Meaning |
|---|---|
| `VM_HOST`, `VM_USER`, `SSH_KEY` | VM address, SSH user, key file (from company secrets) |
| `PG_HOST`, `PG_PORT`, `PG_DBNAME`, `PG_SSLMODE` | existing PostgreSQL server |
| `DATABASE_URL` | owner/migration role URL (used only by the `migrate` step) |
| `DATABASE_URL_STUDENT`, `DATABASE_URL_ADMIN` | URLs for roles `app_student` / `app_admin`; passwords are set by migrate |
| `PUBLIC_HOSTNAME` | public name; needs TLS in front (C14: `COOKIE_SECURE=true`) |
| `ADMIN_CIDRS` | networks allowed to reach admin routes (C7) |

Also needed: a TLS reverse proxy on the VM in front of `web` (127.0.0.1:3000). Not built yet (architecture §8).
The owner role must be allowed to create roles and run alembic in `PG_DBNAME`.

## 1. Prepare the VM (idempotent, does not start the app)
```
VM_HOST=... VM_USER=... SSH_KEY=... deploy/vm/setup-vm.sh --dry-run   # review first
deploy/vm/setup-vm.sh
```
Installs Docker if missing, checks Compose >= 2.24, clones the repo to `/opt/careerguide`, creates
a `.env` skeleton (mode 600) from `deploy/vm/env.vm.example`.

## 2. Configure `.env` on the VM
Fill the placeholders, then `./scripts/init-env.sh` to generate the random secrets
(`RESUME_CODE_PEPPER`, `RATE_LIMIT_KEY`, `ADMIN_SESSION_SECRET`); paste `OPENROUTER_API_KEY` by hand.
Check reachability: `psql "$DATABASE_URL" -c 'select 1'` from the VM.

## 3. Start (staging first)
```
cd /opt/careerguide
export C="docker compose -f docker-compose.yml -f deploy/vm/docker-compose.existing-pg.yml --profile app"
$C config >/dev/null && $C config --services | grep -qx db && echo "db will not start (expected: not listed)"
$C up -d --build --wait
```
The override disables the bundled `db`, puts `migrate` on a network that can reach PostgreSQL,
and makes `api` wait only for `migrate`. Migrations run up only.

## 4. Verify
- `$C ps` shows `api` and `web` healthy; `migrate` exited 0.
- `curl -fsS http://127.0.0.1:3000/` on the VM; through the proxy: `./scripts/check-origin.sh`.
- `/api/health` returns 200 (api healthcheck).

## 5. Update / rollback
- Update: `git pull --ff-only && $C up -d --build --wait`.
- Rollback app: `git checkout <previous tag/sha> && $C up -d --build --wait`.
- Rollback schema: migrations are up-only in production. Restore from a database backup taken
  before the release (take one first; dumps only into an encrypted folder).

## Not covered
TLS proxy, backups schedule, monitoring, DNS. Raise them when the owner gives the go-ahead.
