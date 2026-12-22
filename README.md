# AI Career Pathway Guide

AI career guide for students in Tamil Nadu (Class 12 to final year). Built by the yaaralabs.ai software factory.

## Run it locally (one team laptop, test data only)

**Prerequisites:** Docker with Compose v2, GNU make, Python 3 (only to generate random secrets). Nothing here touches the shared PostgreSQL or any server.

**First run**
```sh
make up
```
`make up` creates `.env` from `.env.example` (mode 600, git-ignored), fills every empty secret with a random value, starts `db` (Postgres 16, port not published), then runs the one-shot `migrate` service: Alembic `upgrade head`, login + password for the `app_student` / `app_admin` roles, and the seed. To use AI, paste `OPENROUTER_API_KEY` (Usha creates it) into `.env`; empty means the app falls back to tap-only/template. There is no Langfuse service; `LANGFUSE_*` names are reserved and unused (ADR-0007).

**App services (`api`, `web`)** are in compose profile `app` and need `api/` (YAA-54) and `app/` (YAA-55) on the branch: `make up-app`. Then open http://localhost:3000. Only `web` is published, on `${WEB_BIND_HOST:-127.0.0.1}:3000`. `api` and `web` run non-root, read-only root FS, all capabilities dropped, no Docker socket; every service logs json-file 10m x 3.

**Reset (deletes the database):** `make down V=-v`, then `make up`.
**Stop, keep data:** `make down`.
**Logs:** `make logs` (all) or `make logs S=api`. **Status:** `make ps`.
**psql in the container:** `make psql` (owner role). Dev data only; never paste real student data.
**Tests:** `make test` (db schema tests in a throwaway Postgres container on 127.0.0.1:55432). api and web tests: see `api/` and `app/` (`pytest`, `npm test`); CI runs them.
**Metric views:** `v_metric_*` views in the `careerguide` database (created by the Observability task, a sibling under YAA-29; not on main yet). Once there: `make psql`, then `\dv v_metric_*` and `select * from v_metric_<name>;`. Views hold aggregates only.
**CI:** `.github/workflows/stack.yml` builds the images, starts db + migrate + seed, runs migrate up, down, up, starts the app profile when `api/` and `app/` exist and runs `scripts/check-origin.sh`, and checks `.env.example` has names only (`scripts/check-env-example.sh`). `db.yml` runs the schema tests.

### PUBLIC_ORIGIN decision (YAA-91, PR #10; raised in CTO review of PR #2)
The architecture default `https://localhost:3000` cannot work: `web` is plain HTTP, so the browser sends `Origin: http://localhost:3000` and every non-GET would get `403 ORIGIN_REJECTED`. **Chosen: compose default `PUBLIC_ORIGIN=http://localhost:3000` with `COOKIE_SECURE=false`**, not a Caddy TLS proxy. Why: the bind address is localhost, which is the exact condition C14 allows `COOKIE_SECURE=false` for (the api refuses to start otherwise); a TLS proxy adds a container and a local CA to trust for no gain on one laptop. Phones on the LAN need TLS (see architecture section 8). `docs/architecture.md` section 12 is updated to match.

### KB seed status
`content/wave1` is on `main` but every row is still `draft` (AI-drafted, waiting for a fact checker's approval), and the KB loader (BE3, YAA-59) puts it in as drafts. There is no approved KB until a fact checker approves it in the admin tool. `KB_SEED=dev` still loads `db/seed/dev_seed.sql`: two fake careers and sample rows, **draft only** (the approval trigger forbids anything else), so students see nothing until rows are approved. Nothing unapproved is ever loaded as approved.

**Local demo (the report needs an approved KB):** after `make up-app`, run `DEMO_ADMIN_PASSWORD='<12+ characters>' make demo-kb`. It loads a small TEST copy of `content/wave1` (6 careers, every title tagged "(e2e test)", built by `e2e/make_test_kb.py`), approves only that copy, and creates two demo admin accounts (`demo_editor`, `demo_checker`, that password). `content/wave1` itself is never approved: it stays draft until a fact checker has checked it. Local only: the loader refuses on `APP_ENV=prod`. Without this step a student can finish the chat and quiz but the report answers 409 (fewer than 3 approved careers).

**KB loader:** `cd api && python -m app.kb.load ../content/wave1 --release R1 --author <admin username>` (env: `DATABASE_URL_ADMIN`; `KB_LOADER_AUTHOR` may replace `--author`). It runs every load check first (blank or equal second area, missing or repeated `tie_priority`, unknown IDs, size/encoding, dates/fees/salaries/colleges, instruction-like text, off-source URLs), stops with a message naming the file, the row ID and the fix, and writes nothing if any check fails. `--dry-run` only checks. `--approve-all-as <fact_checker>` approves what it loaded, for a local database only: it refuses unless `APP_ENV` is `dev` or `test`. Wiring it into `make up` (`db/ops/migrate_and_seed.py`) is a separate step.

**First admin:** `cd api && FIRST_ADMIN_USERNAME=<name> python -m app.admin.bootstrap` (env: `DATABASE_URL_ADMIN`). It asks for the password twice at a prompt (at least 12 characters, not a common one), creates the account with the admin, editor and fact_checker roles, and refuses if any admin user exists. **KB admin API** (`/api/admin/*`, admin network only): cookie login with CSRF double-submit; CSV import to drafts with a per-row report; edit = new draft; one approval by a fact checker who did not write or edit the draft (`403 SELF_APPROVAL`); blocking warnings (instruction-like text, off-source URLs) must be listed in `cleared_warnings` (`422 WARNINGS_NOT_CLEARED`); every action writes one `audit_log` row; an approval bumps `kb_snapshot`, which makes the KB read service reload.
