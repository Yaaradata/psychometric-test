# Architecture: AI career pathway guide (stages 1–4)

Solution Architect · YAA-24 · 18 Dec 2026 · v1.0

**Inputs (the earlier one wins):** the approved `upfront-qa` (rev 4, YAA-22), the approved `tech-spec` (YAA-23), `brief-decisions` and the product brief (YAA-20), and `docs/brief/` in this repo. Section numbers like §4.3 refer to the tech spec. ADR numbers refer to `docs/adr/`.

**Companion documents:** [ADRs](adr/README.md) · [API contract](api-contract.md) (`api/openapi.yaml`) · [AI call design](ai-call-design.md) · threat model (Security & Compliance, `docs/threat-model.md`).

---

## 1. Context

The core rule is that **code drives and AI talks** (ADR-0003). The student's phone only ever talks to our API. The API is the only part that talks to OpenRouter, and it sends nothing but masked text, slot codes and approved KB text.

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
| **Web client** (`app/`, Next.js) | Mobile-first student flow (S1–S11) and admin screens (A1–A6). Renders exactly what the API's `SessionView` says. It holds no flow logic and no thresholds. Answers go through an IndexedDB queue with a monotonic `client_seq` and are replayed in order. The quiz items are cached so the quiz works offline. | No flow rules in the client. All text comes from string files (`app/strings/en.json`). No trackers. | FR-02, FR-05, FR-22, §7 |
| **HTTP routers** | The student API (cookie or `X-Session` auth) and the admin API (cookie + role). Request validation with Pydantic models generated from or checked against `api/openapi.yaml`. | Same-origin only. CSRF protection for admin (double-submit token). | §9.1–9.2 |
| **Session & resume service** | Creates the session, the opaque session token and the 6-character resume code (both stored hashed). Handles resume by code, the 7-day sliding expiry and the `session_event` log. | No personal fields. The code is shown once. Resume never auto-continues. | FR-01–06, ADR-0006 |
| **Conversation controller** | The deterministic state machine of §4.2–4.5: picks the next slot (QF-9 priority), counts questions, applies multi-slot fill and contradictions, runs the confirmation round, and switches the mode to tap-only. It decides; AI only proposes. | 2 attempts per slot, 12 + 1, never re-ask, the 6:00 clock, ≤ 25 words, off-topic ×2, 3 student questions, 1 clarifier per slot. | FR-10–21, ADR-0003 |
| **Quiz engine** | Serves the 30 items. Computes area scores, bands, ranking, tie-breakers (normal or knockout), worth-exploring areas, the strengths map, and picks the reality-check set. | Pure functions; integer arithmetic. | FR-30–33, §6.3 |
| **Pathway builder** | A pure function `build(profile, kb_snapshot, rules_config) → container`. Covers eligibility, idea fit, ranking, main + 2 alternatives, steps, next actions, talk-it-over and the semester plan. Stores `input_hash` and `output_hash`. | No clock, randomness, I/O or AI inside. Sorted inputs. Canonical JSON. | FR-40–43, FR-46, §6.4–6.8, ADR-0004 |
| **Report writer** | Resolves the container IDs to approved KB text and makes the single `report` AI call. Validates the output (§8.3). On failure it fills the approved template from the same container. Saves `report.source`. | The report never blocks; worst case 35 s. | FR-44–49, ADR-0005 |
| **Safety module** | The **masker** (phones, emails, digit runs ≥ 6, @handles → `[hidden]`), the **distress check** (two-level term list from the KB), and **output guardrails** (banned phrases, KB-ID check, length/word budget, the no-number check, the exam dates line). | Masking runs before every AI call, log and store. A distress hit pauses the session before any AI call. | FR-50–51, §11.1–11.2, ADR-0009 |
| **AI gateway** | The only module that imports the HTTP client for OpenRouter. It owns the per-session budget (20 + 1 reserved), timeouts (8 s / 30 s), retry once after 3 s, strict JSON-schema output, validation hooks, the `ai_call` row and the tracer interface. | Refuses unmasked input (masker token check). No session ID, code or IP is ever sent. | FR-56–57, §9.3, ADR-0002, ADR-0005, ADR-0007 |
| **KB read service** | Reads **approved** rows only, for the current `APP_RELEASE` and snapshot. Caches them in memory per `kb_snapshot` version; the cache is reloaded when the snapshot is bumped. | Draft rows are never readable from student paths (separate DB role, see §6). | PW-11, AC-65, ADR-0008 |
| **KB admin & approval service** | CSV import → drafts with a validation report; edit = new draft; one fact-checker approval → live, the old version → superseded; reject; audit log; the snapshot bump. Also covers logs, flagged sessions, users, config and metrics. | Fact-checker role required to approve. Every action is audit-logged. | FR-53–54, §6.10, ADR-0008 |
| **Career matcher** | Exact and fuzzy matching of idea text against `careers.title` and `career_aliases.alias_text` (pg_trgm). Otherwise it takes the AI-suggested IDs and drops any that are not live. | At most 3 IDs. Unmatched → `unmatched_idea_log` (no session ID). | FR-19, §6.2, ADR-0011 |
| **Rate limiter** | Fixed-window counters in PostgreSQL (`rate_limit` table) for resume-code tries and admin logins. | 5 wrong codes per IP per 15 min → 15-min lockout. 5 logins per account+IP per 15 min. | FR-04, §11.3, ADR-0010 |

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

### 4.2 Build and report

`POST /api/sessions/me/report` → the state goes to `BUILDING`. `test_version` is frozen. The builder runs (pure, in ms) and saves `pathway_result`. The report writer resolves the IDs to approved KB text, then makes the `report` call (30 s, retry once after 3 s, within the reserved slot) and validates it. On success `report.source = ai`; otherwise the template is filled and `source = template`. The state goes to `REPORT`. The client shows S8 "Making your pathway…" while it waits; the request returns in ≤ 35 s in the worst case (§10.1).

### 4.3 KB lifecycle

CSV in `content/wave1|wave2` → admin import → `draft` rows (validated, pattern-checked for dates, fees, salaries and colleges) → a fact checker opens the source and approves → `approved`; the previous version becomes `superseded`; `kb_snapshot` + 1 → the KB read cache reloads. Student paths and prompts read only `approved` rows of the current release.

### 4.4 Integrations

OpenRouter is the **only** external integration: `POST https://openrouter.ai/api/v1/chat/completions` over TLS with the `OPENROUTER_API_KEY` bearer. There are no webhooks and no other outbound calls. Fonts and icons are self-hosted, with no CDNs for scripts.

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

## 6. Security architecture (summary; full threat model in `docs/threat-model.md`)

- **No personal data.** There is no field for a name, phone, email, gender, caste, religion or income anywhere in the schema. The masker runs before every AI call, log line and stored turn. The masker is a required gateway input: `GatewayRequest` accepts only a `MaskedText` type, so unmasked strings can't be passed.
- **Student auth:** a random 256-bit session token in an `HttpOnly; Secure; SameSite=Lax` cookie (or the `X-Session` header for tests), stored as SHA-256. The resume code is stored as HMAC-SHA256 with `RESUME_CODE_PEPPER`. Codes are rate-limited (ADR-0006, ADR-0010).
- **Admin auth:** username + argon2id password hash, a server-side session in a cookie signed with `ADMIN_SESSION_SECRET`, a 30-min idle timeout, a CSRF token, a login rate limit, role checks on every route, and an audit log. At most 5 users.
- **Least-privilege DB roles:** `app_student` can SELECT only from the `kb_live_*` views (approved rows of the current release) and read/write session tables. `app_admin` can write KB tables. Migrations run as the owner. This structurally enforces "drafts never reach students" (AC-65).
- **AI-side controls:** strict JSON schemas, validation of every field against allow-lists, KB-ID existence checks, banned-phrase / number / length guardrails, prompt-injection framing (student text sits in a delimited data field and is never concatenated into instructions), and AI output that is never rendered as HTML.
- **Secrets by name only:** `OPENROUTER_API_KEY`, `RESUME_CODE_PEPPER`, `ADMIN_SESSION_SECRET` and `DATABASE_URL` live in a git-ignored `.env`; `.env.example` has the names only; secret scanning runs in CI.
- **Logs:** structured JSON with a redaction filter (masker + header scrubbing: no `Cookie`, `Authorization` or `X-Session`). IPs are used only in memory for rate-limit keys, which are stored as an HMAC of the IP and kept 1 day.
- **Headers:** a strict CSP (`default-src 'self'`, `connect-src 'self'`), `frame-ancestors 'none'`, `Referrer-Policy: no-referrer` and HSTS when served over TLS.

## 7. Observability (this build)

| Signal | Where | Used for |
|---|---|---|
| `ai_call` rows | PostgreSQL (masked input kept 30 days) | AI pass rate, latency, failures, cost (tokens), debugging |
| `session_event` rows | PostgreSQL | State changes, mode switches with a reason, fallbacks, distress pauses → the measures in §10.3 |
| SQL views `v_metric_*` | PostgreSQL | Finish rate, time taken, ratings, clarity rise, AI pass rate, determinism replay, fallback mix (`GET /api/admin/metrics`) |
| Structured logs | stdout (JSON), redacted | Errors and request timing; a request ID per call |
| OpenTelemetry | FastAPI + httpx instrumentation, **no exporter configured** (`OTEL_TRACES_EXPORTER=none`) | Lets a local collector or Grafana stack be added without code changes |
| `Tracer` interface | `api/app/ai/tracing.py`, `NoopTracer` default | Langfuse adapter later, receiving masked prompts only (ADR-0007) |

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
- Only `web` is published (`:3000`). `api` and `db` sit on the internal compose network. For phone testing on the LAN, use a local TLS reverse proxy (Caddy with an internal CA) or test on desktop. DevOps decides in YAA-29.
- The seed loads `content/wave1/` (and `wave2/` for R2) as **drafts**; fact checkers approve them in the admin tool. A one-off bootstrap command creates the first admin (Usha) from an env-provided name and a password typed at a prompt (never in a file).
- `APP_RELEASE=R1|R2` switches the C1 stages and the KB release tag.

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
| The helpline is still a placeholder | A release gate in YAA-30; the distress screen text comes from KB data so it can be updated without code changes. |
| Quiz content (O-1, O-2) | `docs/brief/framework.md` is now in the repo (Part C has 3 activities per area; the spec uses 2 per area). The Data Architect and BA load `interest_items` from it; the architecture is unaffected. |
