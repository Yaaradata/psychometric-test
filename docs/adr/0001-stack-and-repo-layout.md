# ADR-0001: Stack and repo layout

Status: Accepted · 18 Dec 2026 · Solution Architect (YAA-24)

## Context
`brief-decisions` #14 proposed Next.js (`app/`), FastAPI (`api/`), PostgreSQL (`db/`, from `career_test_schema.sql` with the college tables removed), `prompts/`, `content/` and `prototype/`. The approved Q&A (TO-1, TO-4) confirmed Next.js, FastAPI, PostgreSQL and OpenRouter, all running locally on one team laptop. The factory default is a Node.js API, so this needs an explicit decision. Load is small (200 concurrent, 5,000 sessions a month) and the team is small.

## Decision
- **Frontend:** Next.js 15 + TypeScript in `app/`, for the student app and the admin UI (admin routes in a separate bundle).
- **API:** Python 3.12 + FastAPI in `api/`, as **one deployable service with in-process modules** (session, conversation, quiz, builder, report, safety, ai, kb, admin, matching, ratelimit). Pydantic v2, SQLAlchemy 2 async, Alembic, httpx.
- **Database:** PostgreSQL 16 with `pg_trgm` and `pgcrypto`. The schema starts from `docs/brief/career_test_schema.sql` **minus** `district`, `college`, `college_course` (out of scope) **and minus `student`** (personal data, DP-1). Migrations live in `db/`. The Data Architect owns the schema (YAA-25).
- **Run:** Docker Compose with `db`, `api` and `web`, started by one command (DevOps, YAA-29).
- **Repo layout:** `app/`, `api/`, `db/`, `prompts/`, `content/`, `prototype/`, `docs/`. The contract is `api/openapi.yaml`.

## Consequences
- **+** Python is the natural home for the AI gateway, validation and the rule engine, and FastAPI produces OpenAPI natively, so the contract can be checked in CI.
- **+** A single API process keeps the transactions simple (an answer, the profile and slot state commit together).
- **−** Two languages (TS + Python). Mitigation: the web client holds no business logic and only renders `SessionView`; types are generated from the OpenAPI.
- **−** This deviates from the factory default (Node API). It is accepted because the human-approved Q&A chose FastAPI.

## Alternatives
- Node/TypeScript API (factory default): one language, but it conflicts with the approved Q&A and is weaker for the Python-side evaluation tooling.
- Microservices (a separate AI service): unnecessary at this scale and makes local running harder.
- SQLite: simpler, but the cloud phase needs PostgreSQL, and JSONB and pg_trgm are used.
