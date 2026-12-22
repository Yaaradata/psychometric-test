# Architecture: AI career pathway guide (stages 1–4)

Solution Architect · YAA-24 · 18 Dec 2026 · v1.1 (threat-model changes C1–C14 applied, YAA-34)

**Inputs (the earlier one wins):** the approved `upfront-qa` (rev 4, YAA-22), the approved `tech-spec` (YAA-23), `brief-decisions` and the product brief (YAA-20), the [threat model](threat-model.md) (YAA-33), and `docs/brief/` in this repo. Section numbers like §4.3 refer to the tech spec. ADR numbers refer to `docs/adr/`. "TM" refers to the threat model.

**Companion documents:** [ADRs](adr/README.md) · [API contract](api-contract.md) (`api/openapi.yaml`) · [AI call design](ai-call-design.md) · [Threat model](threat-model.md) (Security & Compliance, YAA-33; its §9 changes are mapped in §11 below).

---

## 1. Context

The core rule is that **code drives and AI talks** (ADR-0003). The student's phone only ever talks to our API. The API is the only part that talks to the AI provider (OpenRouter, or the Claude API directly), and it sends nothing but masked text, slot codes and approved KB text.

```mermaid
flowchart LR
  student["Student<br/>(phone browser, anonymous)"]
  team["Team: editors, fact checkers,<br/>safety reviewer, admin"]
  subgraph laptop["Team laptop (docker compose)"]
    web["web: Next.js<br/>student app + admin UI"]
    api["api: FastAPI"]
    db[("PostgreSQL 16<br/>KB + sessions + logs")]
  end
  or["OpenRouter<br/>(no-training providers only)"]
  student -- "HTTPS, session cookie" --> web
  team -- "admin login" --> web
  web -- "/api/* (same origin)" --> api
  api --> db
  api -- "masked text, codes, KB text" --> or
```

Things that are **not** here: no login for students, no third-party analytics, no Langfuse (ADR-0007), no cloud, no shared company PostgreSQL, and no college, seat, fee or date data.

## 2. Components and responsibilities

The API is one FastAPI process made of in-process modules, which gives clear seams without the cost of microservices (ADR-0001). Each module below is a Python package under `api/app/`.

```mermaid
flowchart TB
  subgraph web["web (Next.js, app/)"]
    ui["Student UI: chat/tap, quiz,<br/>report, resume, distress"]
    q["Offline answer queue<br/>(IndexedDB, client_seq)"]
    adm["KB admin & approval UI"]
  end
  subgraph api["api (FastAPI, api/)"]
    r["HTTP routers<br/>student · admin"]
    sess["Session & resume service"]
    cc["Conversation controller<br/>(state machine, hard limits)"]
    quiz["Quiz engine<br/>(scores, tie-breakers, reality check)"]
    pb["Pathway builder<br/>(pure function)"]
    rw["Report writer<br/>+ template fallback"]
    safety["Safety: masker, distress check,<br/>output guardrails"]
    gw["AI gateway<br/>(budget, timeouts, retry,<br/>schema validation, ai_call log, tracer)"]
    kb["KB read service<br/>(approved rows, snapshot)"]
    kbadm["KB admin & approval service"]
    match["Career matcher<br/>(alias + trigram)"]
    rl["Rate limiter (Postgres)"]
  end
  ui --> q --> r
  adm --> r
  r --> sess & cc & quiz & rw & kbadm
  r --> rl
  cc --> safety & gw & kb & match
  quiz --> kb
  rw --> pb & gw & safety
  pb --> kb
  gw --> or["OpenRouter"]
```

| Component | Responsibility | Key rules it owns | Spec |
|---|---|---|---|
| **Web client** (`app/`, Next.js) | Mobile-first student flow (S1–S11) and admin screens (A1–A6). Renders exactly what the API's `SessionView` says. It holds no flow logic and no thresholds. Answers go through an IndexedDB queue with a monotonic `client_seq` and are replayed in order; each entry is deleted as soon as it is acknowledged. The quiz items are cached so the quiz works offline. The `/api` proxy overwrites `X-Forwarded-For` with the real client IP and logs no bodies. | No flow rules in the client. Landing never auto-opens a session; "New student" clears localStorage, IndexedDB and caches (C4). Typed text capped at 500 chars in the UI. All text comes from string files (`app/strings/en.json`). No trackers. AI/KB/student text rendered as text only, never HTML. | FR-02, FR-05, FR-22, §7 |
| **HTTP routers** | The student API (cookie or `X-Session` auth) and the admin API (cookie + role). Request validation with Pydantic models generated from or checked against `api/openapi.yaml`. Student routers get the student DB pool only; admin routers get the admin pool (C1). | Same-origin only: `Origin` check on every non-GET (C8). CSRF double-submit token for admin. Admin routes 404 outside `ADMIN_ALLOWED_CIDRS` (C7). Body ≤ 16 KB on student routes, typed text ≤ 500 chars (C5). Non-echoing 422 handler (C9). | §9.1–9.2 |
| **Session & resume service** | Creates the session, the opaque session token and the 6-character resume code (both stored hashed). Handles resume by code, the 7-day sliding expiry, server-side revoke on "New student" and the `session_event` log. | No personal fields. The code is shown once and never put in a URL. Resume never auto-continues. Unknown or revoked tokens → 401, never adopted. | FR-01–06, ADR-0006 |
| **Conversation controller** | The deterministic state machine of §4.2–4.5: picks the next slot (QF-9 priority), counts questions, applies multi-slot fill and contradictions, runs the confirmation round, and switches the mode to tap-only. It decides; AI only proposes. Owns the distress pause: every student write is refused with `409 SESSION_PAUSED` in `PAUSED_DISTRESS` (C3). | 2 attempts per slot, 12 + 1, never re-ask, the 6:00 clock, ≤ 25 words, off-topic ×2, 3 student questions, 1 clarifier per slot. `self_harm` continue only after a fresh `GET /sessions/me`. | FR-10–21, ADR-0003, ADR-0006 |
| **Quiz engine** | Serves the 30 items. Computes area scores, bands, ranking, tie-breakers (normal or knockout), worth-exploring areas, the strengths map, and picks the reality-check set. | Pure functions; integer arithmetic. | FR-30–33, §6.3 |
| **Pathway builder** | A pure function `build(profile, kb_snapshot, rules_config) → container`. Covers eligibility, idea fit, ranking, main + 2 alternatives, steps, next actions, talk-it-over and the semester plan. Stores `input_hash` and `output_hash`. | No clock, randomness, I/O or AI inside. Sorted inputs. Canonical JSON. | FR-40–43, FR-46, §6.4–6.8, ADR-0004 |
| **Report writer** | Resolves the container IDs to approved KB text and makes the single `report` AI call. Validates the output (§8.3). On failure it fills the approved template from the same container. Saves `report.source`. | The report never blocks; worst case 35 s. | FR-44–49, ADR-0005 |
| **Safety module** | The **masker** (phones, emails, digit runs ≥ 6, @handles → `[hidden]`), the **distress check** (two-level term list from the KB), and **output guardrails** (banned phrases, KB-ID check, length/word budget, the no-number check, the exam dates line). | Masking runs before every AI call, log and store. A distress hit pauses the session before any AI call. | FR-50–51, §11.1–11.2, ADR-0009 |
| **AI gateway** | The only module that imports the HTTP client for OpenRouter. It owns the kill switch and global hourly breaker (C6), the per-session budget (20 + 1 reserved), timeouts (8 s / 30 s), retry once after 3 s, strict JSON-schema output, the provider allow-list check on every response (C6), validation hooks, the `ai_call` row and the tracer interface. | Refuses unmasked input (masker token check). No session ID, code or IP is ever sent. `AI_ENABLED=false` or the breaker open → tap-only/template. | FR-56–57, §9.3, ADR-0002, ADR-0005, ADR-0007 |
| **KB read service** | Reads **approved** rows only, for the current `APP_RELEASE` and snapshot, over the student pool (`app_student`). Caches them in memory per `kb_snapshot` version; the cache is reloaded when the snapshot is bumped. | Draft rows are never readable from student paths (separate DB role and pool, see §6). | PW-11, AC-65, ADR-0008 |
| **KB admin & approval service** | CSV import → drafts with a validation report (size, encoding, date/fee/salary/college patterns, instruction-like text and off-source URLs, C5, C11); edit = new draft; one fact-checker approval by someone other than the author → live, the old version → superseded; reject; audit log; the snapshot bump. Also covers logs (CSV exports formula-neutralised), flagged sessions (date only), users, config and metrics. | Fact-checker role required to approve; `403 SELF_APPROVAL` for own drafts (C2). DB trigger backs this up (C10). Every action is audit-logged; `audit_log` is append-only. | FR-53–54, §6.10, ADR-0008 |
| **Career matcher** | Exact and fuzzy matching of idea text against `careers.title` and `career_aliases.alias_text` (pg_trgm). Otherwise it takes the AI-suggested IDs and drops any that are not live. | At most 3 IDs. Unmatched → `unmatched_idea_log` (no session ID). | FR-19, §6.2, ADR-0011 |
| **Rate limiter** | Fixed-window counters in PostgreSQL (`rate_limit` table) for resume-code tries, admin logins, session creation and the AI hourly breaker. Keys are domain-separated HMACs with `RATE_LIMIT_KEY` (C13). | 5 wrong codes per IP per 15 min → 15-min lockout; global wrong-code counter → `security_event` (C13). 5 logins per account+IP per 15 min. 30 sessions per IP per hour. Client IP: one trusted proxy hop only (C8). | FR-04, §11.3, ADR-0010 |
| **Maintenance jobs** | In-process scheduler (one leader via a Postgres advisory lock, so two workers don't double-run) for the nightly purge (C12). | Purge: `ai_call` text after 30 days, `distress_flag` after 90 days, `rate_limit` after 1 day. | TM I11, §7 |

## 3. Tech stack and why

| Layer | Choice | Why (ADR) |
|---|---|---|
| Student and admin UI | **Next.js 15 (React, TypeScript)**, App Router, mostly static pages + client components; no server-side data fetching against third parties | Confirmed by the Q&A (TO-1). Reuses the prototype screens, has good mobile performance, and can meet the < 1 MB first load with route splitting (ADR-0001) |
| API | **Python 3.12 + FastAPI**, Pydantic v2, SQLAlchemy 2 (async) + Alembic, `httpx` for OpenRouter, `argon2-cffi` | Confirmed by TO-1. Python suits the AI and validation work, and FastAPI serves the OpenAPI contract natively. This is a deliberate exception to the factory default of a Node API (ADR-0001) |
| Database | **PostgreSQL 16** (local Docker) with `pg_trgm` and `pgcrypto` | One database for the KB, sessions and logs. JSONB for the profile and container. Starts from `docs/brief/career_test_schema.sql` with the college and student-identity tables removed (ADR-0001; the Data Architect owns the schema in YAA-25) |
| AI | **OpenRouter**, two model tiers (`OPENROUTER_MODEL_CONVERSATION`, `OPENROUTER_MODEL_REPORT`), strict JSON-schema outputs, a provider allow-list and `data_collection: "deny"` | Confirmed by TO-1 and B-4 (ADR-0002) |
| Observability | `ai_call` and `session_event` tables, SQL views for the measures, structured JSON logs with redaction, and a `Tracer` interface (no-op now). OpenTelemetry instrumentation is wired in but has no exporter by default | No third-party tools in this build (DP-6, DP-7); ready for Langfuse later (ADR-0007) |
| Run | **Docker Compose** (`db`, `api`, `web`) with one command; DevOps finalises this in YAA-29 | Runs locally on one laptop (TO-4) |

**Repo layout** (confirms `brief-decisions` #14, ADR-0001):

```
app/        Next.js student app + admin UI (strings in app/strings/)
api/        FastAPI service; api/openapi.yaml is the contract
  app/{routers,session,conversation,quiz,builder,report,safety,ai,kb,admin,matching,ratelimit}/
db/         Alembic migrations + seed loaders (YAA-25)
prompts/    versioned prompt files + JSON schemas (prompts/<job>/v<semver>/)
content/    KB sheets: wave1/ (R1), wave2/ (R2), tools/
prototype/  clickable prototype exports (YAA-26)
docs/       architecture, ADRs, AI call design, threat model, brief
```

## 4. Data flow

### 4.1 One conversation turn (typed answer)

```mermaid
sequenceDiagram
  participant W as web
  participant R as router
  participant C as conversation controller
  participant S as safety
  participant G as AI gateway
  participant O as OpenRouter
  participant D as PostgreSQL
  W->>R: POST /api/sessions/me/answers {client_seq, slot, input:text, text}
  R->>D: idempotency check (session, client_seq)
  R->>C: handle(answer)
  C->>S: mask(text) → masked
  C->>S: distress_terms(masked)
  alt distress hit
    C->>D: state=PAUSED_DISTRESS, distress_flag (masked)
    C-->>W: SessionView{step: distress}
  else no hit
    C->>G: understand(slot, stage slots, masked, kb_snippets)
    G->>G: budget check (≤ 20), 8 s timeout, retry once after 3 s
    G->>O: chat/completions (json_schema strict)
    O-->>G: JSON
    G->>G: schema validation
    G->>D: ai_call row (masked input, output, status)
    G-->>C: result | failure
    C->>C: AI distress flag? → pause. Else accept items (allowed value, conf ≥ 0.7, stage)
    C->>D: slot_state, profile, turn rows (same transaction)
    C->>C: pick next slot → word call (if the budget policy allows) or standard wording
    C-->>W: SessionView{step: question, ...}
  end
```

A **tap answer** follows the same path without masking, the distress check or the understand call. The value is checked against the allowed list and saved.

Before any of this, the router refuses the request if the `Origin` is wrong (403), the body is over 16 KB (413) or the text is over 500 characters (`422 TEXT_TOO_LONG`, without echoing the text), and the controller refuses it with `409 SESSION_PAUSED` if the session is in `PAUSED_DISTRESS`. The gateway step also checks `AI_ENABLED` and the hourly breaker before the budget; if either refuses, the answer is handled as in tap-only mode.

### 4.2 Build and report

`POST /api/sessions/me/report` → the state goes to `BUILDING`. `test_version` is frozen. The builder runs (pure, in ms) and saves `pathway_result`. The report writer resolves the IDs to approved KB text, then makes the `report` call (30 s, retry once after 3 s, within the reserved slot) and validates it. On success `report.source = ai`; otherwise the template is filled and `source = template`. The state goes to `REPORT`. The client shows S8 "Making your pathway…" while it waits; the request returns in ≤ 35 s in the worst case (§10.1).

### 4.3 KB lifecycle

CSV in `content/wave1|wave2` → admin import (≤ 2 MB, UTF-8) → `draft` rows (validated, pattern-checked for dates, fees, salaries and colleges, and for instruction-like text and off-source URLs, which the approver must clear) → a fact checker **other than the author or last editor** opens the source and approves (a DB trigger also requires `approved_by` and an audit row) → `approved`; the previous version becomes `superseded`; `kb_snapshot` + 1 → the KB read cache reloads. Student paths and prompts read only `approved` rows of the current release.

### 4.4 Integrations

The AI provider is the **only** external integration, one of two chosen by `AI_PROVIDER` (ADR-0014): `openrouter` (default) = `POST https://openrouter.ai/api/v1/chat/completions` over TLS with the `OPENROUTER_API_KEY` bearer; `anthropic` = `POST https://api.anthropic.com/v1/messages` over TLS with the `ANTHROPIC_API_KEY` in `x-api-key`. Both sit behind the same gateway. There are no webhooks and no other outbound calls. Fonts and icons are self-hosted, with no CDNs for scripts.

## 5. Non-functional targets and how they are met

| Target (§10.1) | How the design meets it |
|---|---|
| First load < 1 MB, interactive < 3 s on 4G | Static student routes, no UI framework bloat, a system font stack or one self-hosted subset font, the admin UI in a separate route bundle that is never loaded by students, and images avoided. CI checks the bundle size. |
| Non-AI API p95 < 300 ms at 200 concurrent sessions | Single-row reads and writes by primary key, the KB served from an in-memory snapshot cache, the async SQLAlchemy pool (20 connections), and the builder as pure CPU (< 50 ms). Two uvicorn workers. Load test in YAA-28 (AC-69). |
| AI turn p95 < 4 s, hard timeout 8 s | The fast conversation model, small prompts (≤ 1.5k tokens in, ≤ 300 out), `max_tokens` caps, and an 8 s client timeout in the gateway. The UI shows a typing indicator. Worst case is one retry (8 + 3 + 8 s), then tap-only. |
| Report ≤ 35 s worst case | 30 s report timeout. The retry happens only if the first attempt failed early, so total time is bounded at 35 s: the gateway passes a deadline and the retry is skipped when it can't finish by then. Then the template (ms). |
| 200 concurrent / 5,000 sessions a month | One laptop is ample: ~1 req/s average and tens of req/s peak. PostgreSQL easily holds this volume. |
| Durability: no answer lost | Client IndexedDB queue + `client_seq` idempotency key, unique `(session_id, client_seq)`, and every answer committed in one transaction with its profile update. |
| Determinism 100% | Pure builder + canonical JSON + `output_hash`. The CI test and the nightly replay view (ADR-0004). |
| Accessibility WCAG 2.1 AA | Every question is answerable with buttons. Semantic HTML, focus management on each new message, 44 px tap targets. axe check in CI. |
| Availability | Local prototype: best effort. Every AI failure degrades to tap-only or the template; the app works with OpenRouter fully down (AC-63). |
| i18n readiness | All student text in string files; prompts are English only. |

## 6. Security architecture (summary; full threat model in [`threat-model.md`](threat-model.md))

- **No personal data.** There is no field for a name, phone, email, gender, caste, religion or income anywhere in the schema. The masker runs before every AI call, log line and stored turn. The masker is a required gateway input: `GatewayRequest` accepts only a `MaskedText` type, so unmasked strings can't be passed. The UI shows "Please don't type your name, phone or address." above the text box.
- **Student auth:** a random 256-bit session token in an `HttpOnly; Secure; SameSite=Lax; Path=/api` cookie (or the `X-Session` header for tests, refused when `APP_ENV=prod`, which is the default; C14), stored as SHA-256. Unknown or revoked tokens get 401 and are never adopted. The resume code is stored as HMAC-SHA256 with `RESUME_CODE_PEPPER`, travels only in POST bodies, and is rate-limited (ADR-0006, ADR-0010).
- **Shared phones (C4):** landing never auto-opens a session; "New student" (`DELETE /api/sessions/me`) revokes the token server-side and the client clears localStorage, the IndexedDB queue and caches (ADR-0006).
- **Distress pause is enforced by the server (C3):** in `PAUSED_DISTRESS` every student write except `distress/resume` returns `409 SESSION_PAUSED`; for `self_harm`, `continue` is accepted only after a fresh `GET /api/sessions/me` (S11). No timers or auto-continue anywhere.
- **Input limits (C5):** typed text ≤ 500 characters in the UI and the API (`422 TEXT_TOO_LONG`), student request bodies ≤ 16 KB (`413`), CSV import ≤ 2 MB (`413`). Masker regexes are linear-time (tested with a 10 KB input).
- **Admin auth:** username + argon2id password hash (≥ 12 chars, common-password list refused), a server-side session in a cookie signed with `ADMIN_SESSION_SECRET` (`SameSite=Strict`), a 30-min idle and 12-h absolute timeout, a CSRF token, a login rate limit, role checks on every route, re-entry of the password for role changes, and an audit log. At most 5 users. **Network restriction (C7):** admin routes return 404 unless the client is in `ADMIN_ALLOWED_CIDRS` (default localhost only). TOTP is a pilot gate (P6).
- **Request origin and client IP (C8):** every non-GET (student and admin) must carry `Origin: PUBLIC_ORIGIN`, else `403 ORIGIN_REJECTED`; student writes must be `application/json`. The `web` proxy overwrites `X-Forwarded-For`; the api trusts exactly one hop and only from `TRUSTED_PROXY`.
- **Least-privilege DB roles, one pool each (C1):** `app_student` can SELECT only from the `kb_live_*` views (approved rows of the current release) and read/write session tables; it connects with `DATABASE_URL_STUDENT`. `app_admin` can write KB tables and append to `audit_log`; it connects with `DATABASE_URL_ADMIN`. Migrations and the bootstrap command use the owner `DATABASE_URL` and nothing else does. The dependency-injection wiring gives student routers only the student session factory; a unit test asserts that no module under `routers/student`, `session`, `conversation`, `quiz`, `report`, `builder`, `matching` or `kb/read` imports the admin pool. This structurally enforces "drafts never reach students" (AC-65, SEC-40).
- **Approval integrity (C2, C10, C11):** four-eyes (approver ≠ author and last editor, `403 SELF_APPROVAL`; still one approval per B-3), a DB trigger that allows `approved` only with `approved_by` and an audit row in the same transaction, `audit_log` append-only for `app_admin`, `distress_flag` with no FK or column linking it to `session`, and a blocking import warning for instruction-like text and off-source URLs (ADR-0008).
- **AI-side controls:** strict JSON schemas, validation of every field against allow-lists, KB-ID existence checks, banned-phrase / number / length guardrails, prompt-injection framing (student text sits in a delimited data field and is never concatenated into instructions), and AI output that is never rendered as HTML. Provider allow-list checked on every response; `AI_ENABLED` kill switch and `AI_GLOBAL_HOURLY_CALL_LIMIT` breaker against denial of wallet (C6, ADR-0002).
- **Secrets by name only:** `OPENROUTER_API_KEY`, `RESUME_CODE_PEPPER`, `RATE_LIMIT_KEY`, `ADMIN_SESSION_SECRET`, `DATABASE_URL`, `DATABASE_URL_STUDENT`, `DATABASE_URL_ADMIN` (and the role passwords inside them) live in a git-ignored `.env` (mode 600); `.env.example` has the names only; gitleaks runs in CI and pre-commit; nothing secret in `web` or any `NEXT_PUBLIC_*` variable. Full list in §12.
- **Logs and redaction (C9):**
  - A custom `RequestValidationError` handler returns `422 VALIDATION_ERROR` / `TEXT_TOO_LONG` with field paths and error types only, never the `input` value; exception logs drop locals and request bodies.
  - The uvicorn access log is **off** (`--no-access-log`); a redacting middleware logs one JSON line per request: method, path without query string, status, duration, request ID. Never logged: `Cookie`, `Set-Cookie`, `Authorization`, `X-Session`, `X-CSRF-Token`, bodies, query strings, raw text, codes, tokens, raw IPs.
  - The Next.js proxy logs no bodies or headers.
  - PostgreSQL: `log_statement=none`, `log_min_error_statement=panic`, `log_parameter_max_length_on_error=0`, `log_parameter_max_length=0`.
  - Container logs rotate (`json-file`, `max-size 10m`, `max-file 3`).
  - IPs are used only in memory for rate-limit keys, which are stored as a domain-separated HMAC and kept 1 day (C13).
- **Headers:** a strict nonce-based CSP (`default-src 'self'`, `connect-src 'self'`), `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and HSTS when served over TLS.
- **Safe defaults (C14):** `APP_ENV=prod` in compose; the api refuses to start with `COOKIE_SECURE=false` unless `WEB_BIND_HOST` is localhost.

## 7. Observability (this build)

| Signal | Where | Used for |
|---|---|---|
| `ai_call` rows | PostgreSQL (masked input and output text kept 30 days, metrics columns kept) | AI pass rate, latency, failures, cost (tokens), provider used, debugging (SQL only; no admin screen) |
| `session_event` rows | PostgreSQL | State changes, mode switches with a reason (incl. `breaker`, `ai_disabled`), fallbacks, distress pauses, token revokes → the measures in §10.3 |
| `security_event` rows | PostgreSQL (no IPs, no session IDs) | `resume_bruteforce_suspected` (global wrong-code counter, C13), `ai_breaker_open` (C6), `admin_lockout`. Shown as a dashboard tile |
| SQL views `v_metric_*` | PostgreSQL | Finish rate, time taken, ratings, clarity rise, AI pass rate, determinism replay, fallback mix, AI calls/tokens per hour and breaker state, security events (`GET /api/admin/metrics`). Aggregates only; no view exposes session IDs |
| Structured logs | stdout (JSON), redacted (§6, C9); container log rotation 10 MB × 3 | Errors and request timing; a request ID per call |
| OpenTelemetry | FastAPI + httpx instrumentation, **no exporter configured** (`OTEL_TRACES_EXPORTER=none`); span attributes exclude bodies, query strings and headers | Lets a local collector or Grafana stack be added without code changes |
| `Tracer` interface | `api/app/ai/tracing.py`, `NoopTracer` default | Langfuse adapter later, receiving masked prompts only (ADR-0007) |

**Retention and purge job (TM I11, C12).** A scheduled task inside the api (`api/app/jobs/purge.py`, nightly at 02:30 local, one leader via `pg_try_advisory_lock`, connecting with the admin pool) runs:

| Data | Rule | How |
|---|---|---|
| `ai_call.input_masked`, `ai_call.output` | Older than 30 days | Set to NULL; `input_sha`, model, provider, status, latency and token columns kept for metrics |
| `distress_flag` | Older than 90 days | DELETE |
| `rate_limit` | `window_start` older than 1 day | DELETE |
| `security_event` | Older than 90 days | DELETE |
| `ai_call.text_purged_at` | Stamp set when the text is cleared (migration 0014) | `app_admin` cannot SELECT the text columns, so the stamp is how the job finds rows still holding text and counts what it cleared |
| `turn` / `profile` of expired sessions | Kept until DP-3 is decided (test data only) | Purge rule required before the pilot (P4) |

Each run logs one summary line (counts only) and writes an `audit_log` row (`purge_run`, actor `system:purge`). `make purge` runs it on demand (`python -m app.jobs purge`); a time-travel test covers it (SEC-33). The Data Architect (YAA-25) gives `app_admin` exactly the UPDATE/DELETE rights the job needs on these tables, and no UPDATE, DELETE or TRUNCATE on `audit_log` (INSERT/SELECT only, ADR-0008).

**Determinism replay (YAA-85).** In the same run, under the same lock, the job rebuilds up to `REPLAY_BATCH` stored final results that have not been replayed yet: stored profile + the KB snapshot of the stored `kb_version` + the current rules, and compares the new `output_hash` with the stored one. The result goes to `determinism_replay` (read by `v_metric_determinism`; target 100% identical). The profile reaches the admin pool only through `determinism_replay_inputs()` (migration 0014, SECURITY DEFINER, no session id in the result); `app_admin` still has no grant on `profile` or `pathway_result`. Results built under other rules versions are skipped, not counted as mismatches.

## 8. Deployment view

### Phase 1 (now): one team laptop
```mermaid
flowchart LR
  subgraph compose["docker compose (one command: make up)"]
    db[("db: postgres:16<br/>volume pgdata")]
    api["api: uvicorn :8000<br/>alembic upgrade on start"]
    web["web: next start :3000<br/>proxies /api → api:8000"]
  end
  browser["Phone/desktop browser on LAN"] --> web --> api --> db
  api -->|HTTPS| or["OpenRouter"]
```
- Only `web` is published, bound to `127.0.0.1:3000` by default (`WEB_BIND_HOST`). `api` and `db` sit on the internal compose network; the db port is never published. **Decision (YAA-91):** the local compose serves `web` over plain HTTP on `127.0.0.1:3000`, with `PUBLIC_ORIGIN=http://localhost:3000` and `COOKIE_SECURE=false` (allowed because the bind address is localhost, C14). No Caddy by default: one fewer container and certificate to trust, and the origin check still runs for real. For phone testing on the LAN, add a TLS proxy (Caddy with an internal CA), set `PUBLIC_ORIGIN=https://…`, `COOKIE_SECURE=true` and `WEB_BIND_HOST` to the LAN address; never turn `COOKIE_SECURE` off for LAN use (C14). The proxy is not built yet.
- Compose defaults: `APP_ENV=prod` (C14); `ADMIN_ALLOWED_CIDRS=127.0.0.1/32,::1/128` (C7); `TRUSTED_PROXY` = the `web` service; `logging: json-file, max-size 10m, max-file 3` on every service (C9); Postgres started with the logging settings in §6 (C9). `api` and `web` run as non-root, no `privileged`, no Docker socket mount, read-only root FS where possible.
- **DB roles and URLs (C1):** the `db` init/migration step creates `app_student` and `app_admin` with their grants. The `api` container gets `DATABASE_URL_STUDENT` and `DATABASE_URL_ADMIN` for the two runtime pools; `DATABASE_URL` (owner) is passed only to the one-shot `migrate` step (`alembic upgrade`) and the bootstrap command, not to the long-running api process.
- The seed loads `content/wave1/` (and `wave2/` for R2) as **drafts** (the approval trigger makes anything else fail); fact checkers approve them in the admin tool. A one-off bootstrap command creates the first admin (Usha) from an env-provided name and a password typed at a prompt (never in a file).
- `APP_RELEASE=R1|R2` switches the C1 stages and the KB release tag.
- **Laptop host (TM I12):** full-disk encryption, screen lock, `.env` mode 600, DB dumps only into an encrypted folder (attested by the laptop owner, SEC-66).

### Phase 2 (later, not in this build): cloud
Same three containers. PostgreSQL moves to a managed service in an India region (re-check DP-4/X-3 with TNSDC). Terraform for the network, DB, container service and secrets manager. Add TLS at the load balancer and Langfuse with masked prompts. This needs no application change beyond env vars.

## 9. Delivery in two content releases

There is one codebase. Release 1 ships stages 1–2 with the wave 1 KB; Release 2 switches on stages 3–4 (`APP_RELEASE=R2`) with the wave 2 KB, degree subjects, internship types and the semester plan. Stage-3/4 code paths are built and tested from the start against fixture KB data, so R2 is content + config, not new architecture.

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| The 20-call budget is too small for 12 questions × (word + understand) | Budget policy in the AI call design: understand calls take priority, and word calls are skipped when the remaining budget is less than about 1 per remaining slot. Standard wording is always available. |
| The model returns non-conforming JSON | Strict `json_schema` + `require_parameters: true`, so only providers that support it are used. Pydantic validation, retry once, then fallback. Model candidates are evaluated on the 50 test profiles (YAA-27/28). |
| The approved KB is incomplete at the demo | Builder rules degrade gracefully (honest "not in our list yet"); the report never invents. |
| Prompt injection via typed answers | Data-only framing, outputs restricted to enums and KB IDs, no tool use, and the output is never executed or rendered as HTML (threat model). |
| Helpline on the distress screen | **Decided by the owner, 21 Dec:** Tele-MANAS on 14416 (free, 24 hours) and 112 for emergencies. The text is the KB row `DS_HELPLINE_EN` in `content/wave1/distress_screen_text.csv` (part `helpline_block`), loaded as a draft; the release gate in YAA-30 now only needs that row approved and `app_config.helpline_block_id` set to it. A Tamil row follows after Usha's Tamil check. Changing the text later is a KB edit, not a code change. |
| Quiz content (O-1, O-2) | `docs/brief/framework.md` is now in the repo (Part C has 3 activities per area; the spec uses 2 per area). The Data Architect and BA load `interest_items` from it; the architecture is unaffected. |
| Denial of wallet (no spend cap, B-4) | Per-session cap, session-creation limit, input caps and the hourly AI breaker + kill switch (C6). A per-key credit limit before the pilot goes to the BA's next Q&A round. |
| Shared phones | No auto-resume, server-side revoke, client clean-up (C4). |

## 11. Threat-model changes applied (TM §9, YAA-34)

| # | Change | Where it is now |
|---|---|---|
| C1 | Two runtime pools: `DATABASE_URL_STUDENT` (`app_student`), `DATABASE_URL_ADMIN` (`app_admin`); owner `DATABASE_URL` for migrations/bootstrap only; student routers never get the admin pool | §2 routers row, §6 "Least-privilege DB roles", §8 "DB roles and URLs", §12 |
| C2 | Four-eyes approval, `403 SELF_APPROVAL`, still one approval | ADR-0008; `api/openapi.yaml` `approveKbRow`; §6 "Approval integrity" |
| C3 | `409 SESSION_PAUSED` on student writes in `PAUSED_DISTRESS`; `self_harm` continue only after a fresh `GET /sessions/me` | ADR-0006; `api/openapi.yaml` (all student writes, `resumeAfterDistress`); §2 controller row; §6 |
| C4 | No auto-resume on landing; `DELETE /sessions/me` revokes server-side; client clears localStorage, IndexedDB, caches | ADR-0006; `api/openapi.yaml` `forgetMySession`; §2 web client row; §6 |
| C5 | Text ≤ 500 chars (`422 TEXT_TOO_LONG`), student bodies ≤ 16 KB, CSV ≤ 2 MB | `api/openapi.yaml` (`AnswerRequest`, `PayloadTooLarge`, `importKbSheet`); ADR-0008; §4.1, §6 |
| C6 | `AI_GLOBAL_HOURLY_CALL_LIMIT`, `AI_ENABLED`; `ai_call.provider_used` recorded, non-allow-listed provider rejected | ADR-0002; `ai-call-design.md` §2, §4, §9; §2 gateway row; §12 |
| C7 | `ADMIN_ALLOWED_CIDRS` (default localhost, 404 elsewhere); TOTP before pilot | ADR-0010; `api/openapi.yaml` conventions; §6, §8, §12 |
| C8 | Origin check on every non-GET; proxy overwrites XFF; one trusted hop | ADR-0010; `api/openapi.yaml` conventions (`ORIGIN_REJECTED`); §2, §6 |
| C9 | Non-echoing 422 handler; redacting logger instead of uvicorn access log; PG error-parameter logging off; container log rotation | §6 "Logs and redaction", §7, §8; `api/openapi.yaml` `ValidationError` |
| C10 | DB trigger for `approved` + audit row; `audit_log` append-only for `app_admin`; `distress_flag` no FK to `session` | ADR-0008; §6; handed to the Data Architect (YAA-25) |
| C11 | KB import/edit check for instruction-like text and off-source URLs (blocking warning) | ADR-0008; `api/openapi.yaml` `ApprovalInput.cleared_warnings`, `WARNINGS_NOT_CLEARED`; §4.3 |
| C12 | Purge job: `ai_call` text 30 d, `distress_flag` 90 d, `rate_limit` 1 d | §7 "Retention and purge job"; §2 maintenance row |
| C13 | Domain-separated rate-limit key (`RATE_LIMIT_KEY`, `"rl-ip:"`); global wrong-code counter → `security_event` | ADR-0010; §2 rate limiter row; §7; §12 |
| C14 | `APP_ENV=prod` default; `COOKIE_SECURE=false` refused unless bound to localhost | ADR-0006; §6, §8, §12 |

## 12. Configuration and environment variables

Names only; values live in the git-ignored `.env` (mode 600). `.env.example` lists every name with a non-secret placeholder or default. **Secret** = never logged, never in `web` or any `NEXT_PUBLIC_*`, never in task comments.

| Name | Container | Secret | Default | Purpose |
|---|---|---|---|---|
| `DATABASE_URL` | migrate / bootstrap only | yes | — | Owner role; Alembic migrations, role/grant setup, first-admin bootstrap (C1) |
| `DATABASE_URL_STUDENT` | api | yes | — | `app_student` pool for student routers and KB read (C1) |
| `DATABASE_URL_ADMIN` | api | yes | — | `app_admin` pool for admin routers, KB approval, purge job (C1) |
| `OPENROUTER_API_KEY` | api | yes (when `AI_PROVIDER=openrouter`) | — | Dedicated key for this product (ADR-0002) |
| `RESUME_CODE_PEPPER` | api | yes | — | HMAC pepper for resume codes only (ADR-0006) |
| `RATE_LIMIT_KEY` | api | yes | — | HMAC key for rate-limit buckets, domain-separated (C13) |
| `ADMIN_SESSION_SECRET` | api | yes | — | Signs the admin session cookie (ADR-0010) |
| `APP_ENV` | api, web | no | `prod` | `dev`/`test` enable `X-Session`; `prod` refuses it (C14) |
| `APP_RELEASE` | api | no | `R1` | `R1` / `R2` content release |
| `PUBLIC_ORIGIN` | api | no | `http://localhost:3000` | Expected `Origin` on non-GET requests (C8). Must equal what the browser shows: the local compose serves plain HTTP on localhost, so the default is `http://` (YAA-91; use `https://…` only behind a TLS proxy) |
| `TRUSTED_PROXY` | api | no | the `web` service address | Only peer whose `X-Forwarded-For` (one hop) is honoured (C8) |
| `ADMIN_ALLOWED_CIDRS` | api | no | `127.0.0.1/32,::1/128` | Admin routes 404 elsewhere (C7) |
| `COOKIE_SECURE` | api | no | `true` in the api; `false` in the local compose | `false` allowed only when `WEB_BIND_HOST` is localhost; startup refuses otherwise (C14). Browsers accept `Secure` cookies on `http://localhost`, so keep `true` if you can; the compose uses `false` because the `Secure` flag on plain HTTP is not honoured by every browser/webview |
| `WEB_BIND_HOST` | compose, api | no | `127.0.0.1` | Host address the `web` port is published on |
| `AI_ENABLED` | api | no | `true` | Kill switch → tap-only/template (C6) |
| `REPORT_TEMPLATE_FALLBACK` | api | no | `false` | `true` uses the report sheet shipped with the api while the KB has none (local demo; `scripts/init-env.sh` sets it) |
| `AI_GLOBAL_HOURLY_CALL_LIMIT` | api | no | `2000` | Global hourly breaker (C6) |
| `AI_CALL_CAP` | api | no | `20` | Per-session conversation calls (+1 reserved report) |
| `AI_TIMEOUT_CONVERSATION_S`, `AI_TIMEOUT_REPORT_S` | api | no | `8`, `30` | Per-attempt timeouts (ADR-0005) |
| `OPENROUTER_MODEL_CONVERSATION`, `OPENROUTER_MODEL_REPORT` | api | no | — | Pinned model slugs (ADR-0002) |
| `OPENROUTER_PROVIDER_ALLOWLIST` | api | no | — | Comma-separated provider slugs; also checked on every response (C6) |
| `AI_PROVIDER` | api | no | `openrouter` | `openrouter` or `anthropic` (direct Claude API, ADR-0014). The startup log names the provider in use |
| `ANTHROPIC_API_KEY` | api | yes | — | Only for `AI_PROVIDER=anthropic`; `OPENROUTER_API_KEY` may then stay empty |
| `ANTHROPIC_MODEL_CONVERSATION`, `ANTHROPIC_MODEL_REPORT` | api | no | — | Exact versioned Claude model names, no aliases (ADR-0014) |
| `AI_PROVIDER_ALLOWLIST` | api | no | `OPENROUTER_PROVIDER_ALLOWLIST` | Serving providers accepted on every response, for either provider; with `anthropic` it must contain `anthropic` |
| `RESUME_GLOBAL_ALERT_THRESHOLD` | api | no | `200` | Wrong codes per 15 min, all IPs, before a `security_event` (C13) |
| `MAX_STUDENT_BODY_BYTES`, `MAX_TEXT_CHARS`, `MAX_IMPORT_BYTES` | api | no | `16384`, `500`, `2097152` | Input limits (C5); lowering is allowed, raising needs a security review |
| `OTEL_TRACES_EXPORTER` | api | no | `none` | No exporter in this build (ADR-0007) |
| `MAINTENANCE_ENABLED` | api | no | `true` | Run the nightly purge and determinism replay inside the api (one leader, §7) |
| `MAINTENANCE_AT` | api | no | `02:30` | Local time of the nightly run (`HH:MM`); a bad value stops startup |
| `MAINTENANCE_TZ` | api | no | `Asia/Kolkata` | Time zone of `MAINTENANCE_AT` (IANA name) |
| `REPLAY_BATCH` | api | no | `200` | Stored results replayed per night (1 to 500) |
| `POSTGRES_PASSWORD` | db (compose only) | yes | generated | Owner password of the local `db` container; `make up` generates it and builds `DATABASE_URL` from it (YAA-91) |
| `KB_SEED` | migrate (compose only) | no | `wave1` when `APP_ENV` is `dev`/`test`, else `none` | `wave1` creates the `dev_editor` and `dev_checker_a` accounts if missing and runs `python -m app.kb.load content/wave1 --release R1 --approve-all-as dev_checker_a` (owner-approved content, dev/test only; re-run is a no-op; refused under `APP_ENV=prod`, where approval goes through the admin tool). `dev` loads `db/seed/dev_seed.sql` (draft rows only); `none` loads nothing |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | none | — | — | Reserved, unused (ADR-0007) |
