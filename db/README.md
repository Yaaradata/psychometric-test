# db/: PostgreSQL schema for the career guide

Owner: Data Architect (YAA-25 / YAA-37). Data model and grants: [`docs/data-model.md`](../docs/data-model.md).

- `migrations/000N_*.up.sql` / `.down.sql`: ordered, reversible plain-SQL migrations (the source of truth).
- `alembic/`: thin Alembic wrapper; each revision runs the matching SQL file (`alembic upgrade head`).
- `seed/dev_seed.sql`: fake, draft-only dev data.
- `queries/metrics.sql`: saved debug queries over `ai_call` (by job, slot, latency, validation failures, fallback). Run in psql on a local database: `psql "$DATABASE_URL" -f db/queries/metrics.sql` (`-v window="'7 days'"` changes the time window).
- Migration 0009 adds the `v_metric_*` success-measure views (aggregates only, readable by `app_admin` only); `GET /api/admin/metrics` reads them. Definitions: [`docs/metrics.md`](../docs/metrics.md).
- Migration 0010 adds the KB columns and the `glossary` table for wave-1 sheet data the tables could not hold (ADR-0013), plus the `kb_rebuild_live_view(table)` helper.
- `tests/`: pytest suite (approval trigger, grants, privacy, flow rules, up/down, career tie-rule columns, metric views, KB sheet gaps).

## Run locally (throwaway database only)

```sh
docker run -d --name careerdb-test -e POSTGRES_PASSWORD=<pick-one> -p 127.0.0.1:55432:5432 postgres:16
cd db && pip install -r requirements-dev.txt
export TEST_DATABASE_URL=postgresql://postgres:<pick-one>@127.0.0.1:55432/postgres
python -m pytest                       # creates and drops its own databases
DATABASE_URL=${TEST_DATABASE_URL%/postgres}/scratch alembic -c alembic.ini upgrade head   # after CREATE DATABASE scratch
```

Never point `DATABASE_URL` or `TEST_DATABASE_URL` at the shared PostgreSQL instance. Only DevOps applies
migrations to shared environments. Runtime roles `app_student` / `app_admin` are created NOLOGIN;
DevOps (YAA-29) sets LOGIN and passwords from `DATABASE_URL_STUDENT` / `DATABASE_URL_ADMIN`.
