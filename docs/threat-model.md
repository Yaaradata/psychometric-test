# Threat model: AI career pathway guide (stages 1–4)

Security & Compliance · YAA-33 (for YAA-24) · 18 Dec 2026 · v1.0

**Inputs (the earlier one wins):** `upfront-qa` rev 4 (YAA-22, approved), `tech-spec` (YAA-23, approved), the YAA-24 architecture, ADRs 0001–0012 and the API contract. Section numbers like §4.7 refer to the tech spec. ADR-00xx refers to `docs/adr/`. Module names are the ones in `docs/architecture.md` §2.

**Scope:** Release 1 and Release 2 on one team laptop (docker compose: `web`, `api`, `db`), test data only, OpenRouter as the only external call. A **pilot gate** (§8) lists what must change before any real student, especially a minor, uses it.

**Ratings.** Likelihood (L) and Impact (I) are H/M/L for *this build* (local, test data). **Arch** in the "Status" column means the control is already in the architecture or an ADR. **New** in the "Status" column means the control is not yet in the architecture or ADRs and is requested in §9.

---

## 1. Assets

| # | Asset | Where | Why it matters | Sensitivity |
|---|---|---|---|---|
| A1 | Student free text (typed answers, student questions, "Other" texts) | Masked in `turn`, `ai_call` (30 days), `distress_flag` (90 days), `unmatched_idea_log`; raw only in request memory and in the phone's IndexedDB queue | May contain personal data the student types anyway; may reveal distress | High at pilot; Medium now (test data) |
| A2 | Structured profile and report (marks band, worries, family source, interest scores) | `profile`, `pathway_result`, `report` | Sensitive about a minor even without a name | Medium |
| A3 | Distress flags | `distress_flag`, `session.state` | Safety of a possibly at-risk minor | High |
| A4 | Session token, resume code | Cookie `cg_session` / localStorage (code reminder); DB stores SHA-256 / HMAC only | Opens one student's session and report for 7 days | Medium |
| A5 | Approved KB (careers, courses, exams, distress terms, banned phrases, templates) | KB tables, `kb_live_*` views, in-memory cache | Correctness and safety of every report; distress detection quality | High (integrity) |
| A6 | Admin accounts and sessions | `admin_user` (argon2id), `admin_session` | Control of the KB, the flagged-session view, users and config | High |
| A7 | Secrets: `OPENROUTER_API_KEY`, `RESUME_CODE_PEPPER`, `ADMIN_SESSION_SECRET`, `DATABASE_URL` (and the DB role passwords) | Git-ignored `.env` on the laptop, container env | Key theft = unlimited spend; pepper theft = offline code brute force | High |
| A8 | OpenRouter budget (no spend cap, B-4) | OpenRouter account | Denial of wallet | Medium |
| A9 | Audit log, `ai_call`, `session_event` | DB | Accountability for approvals; evidence | Medium |
| A10 | The laptop itself (DB volume `pgdata`, `.env`, backups) | Team laptop | Holds everything above | High |

**Personal data inventory (this build).** No field for name, phone, email, address, school, gender, caste, religion or income exists (DP-1, §11.1). The only personal data that can enter is what a student types anyway (A1), which the masker reduces but cannot remove (§5.1). Pseudonymous identifiers: session UUID, token hash, resume-code hash, HMAC of IP (1 day, rate limiter only).

## 2. Actors

| Actor | Trust | Access | Goals (if hostile) |
|---|---|---|---|
| Student (often 17, a minor) | Untrusted input, but the person we protect | Student API with own cookie | Usually none; may type personal data or distress; may try to "break the bot" |
| Another person on a shared phone | Untrusted | The previous student's cookie or the code on screen | Curiosity: read someone's answers/report |
| Remote attacker on the network (LAN now; internet at pilot) | Untrusted | Student API (unauthenticated `POST /api/sessions`, resume) and the admin login page | Brute-force codes, burn the AI budget, take over admin, inject prompts |
| KB editor | Semi-trusted insider | Admin API (drafts, import) | Mistaken or malicious draft rows |
| Fact checker (Ranjith, Sathish, Usha) | Trusted insider | Approve/reject | Rubber-stamp approval; approving own rows |
| Safety reviewer | Trusted insider | Flagged-session view (masked, no IDs) | Re-identify a student |
| Admin (Usha) | Most trusted | Users, roles, config | Account compromise = full KB control |
| Laptop owner / OS user | Fully trusted | Docker, DB superuser, `.env` | Out of model; covered by host controls (§4.5) |
| OpenRouter and its providers | Trusted processor, outside India | Masked text, slot codes, KB text | Retention/training on prompts; residency |
| LLM output | **Untrusted** (can be steered by injected text) | Proposes values and text | Wrong values, unsafe text, suppressed distress flag |

## 3. Trust boundaries and data flow

| ID | Boundary | Crossing data |
|---|---|---|
| TB1 | Student browser ↔ `web` / `api` | Cookie, answers (raw text), SessionView, report |
| TB2 | Admin browser ↔ `web` / `api` (admin routes) | Admin cookie + CSRF token, KB drafts, CSV, approvals, flagged sessions |
| TB3 | `api` ↔ OpenRouter (internet) | API key, masked text, slot codes, approved KB text → JSON output |
| TB4 | `api` ↔ `db` (two roles: `app_student`, `app_admin`) | Everything stored |
| TB5 | Laptop host ↔ containers (`.env`, volumes, logs) | Secrets, DB files, stdout logs |
| TB6 | KB content pipeline: CSV/AI-drafted sheets → import → draft → approval → live | KB rows that later reach prompts and students |

```mermaid
flowchart LR
  subgraph phone["TB1: student phone (untrusted)"]
    sb["Browser<br/>cookie cg_session<br/>IndexedDB queue (raw text)"]
  end
  subgraph adminpc["TB2: admin browser"]
    ab["Admin UI<br/>admin cookie + CSRF"]
  end
  subgraph laptop["Team laptop (TB5: host trust)"]
    web["web (Next.js)<br/>proxies /api"]
    subgraph api["api (FastAPI)"]
      rt["routers + rate limiter"]
      sf["safety: masker,<br/>distress check, guardrails"]
      cc["controller / quiz /<br/>builder / report writer"]
      gw["AI gateway<br/>(budget, schema, ai_call log)"]
      kbs["KB read (approved only)"]
      kba["KB admin & approval"]
    end
    db[("PostgreSQL<br/>app_student | app_admin")]
    env[".env secrets<br/>pgdata volume, logs"]
  end
  or["OpenRouter → allow-listed providers<br/>(outside India)"]
  csv["CSV sheets / AI-drafted rows<br/>(TB6)"]

  sb -- "TB1: HTTPS, raw text" --> web --> rt
  ab -- "TB2: login, drafts, approve" --> web
  rt --> sf --> cc
  cc --> gw
  cc --> kbs
  rt --> kba
  csv -- "TB6: import → draft" --> kba
  gw -- "TB3: masked text + KB text,<br/>no IDs/IP/code" --> or
  or -- "untrusted JSON" --> gw
  kbs -- "TB4: kb_live_* views" --> db
  cc -- "TB4: masked turns, profile" --> db
  kba -- "TB4: drafts, approvals, audit" --> db
  env -. "TB5" .- api
```

## 4. STRIDE per boundary

Columns: ID, STRIDE letter, threat, likelihood/impact, mitigation, owner module, status (**Arch** / **New**).

### 4.1 TB1: Student browser ↔ web/api

| ID | STRIDE | Threat | L/I | Mitigation | Owner | Status |
|---|---|---|---|---|---|---|
| S1 | S | Guessing a resume code to open someone's session | L/M | 31^6 ≈ 887 M space; 5 wrong/IP/15 min → 15-min lock; peppered HMAC; 7-day expiry. Add a **global** wrong-code counter (e.g. > 200 wrong in 15 min → log a `security_event` and alert in the admin dashboard) against many-IP guessing | Session & resume service, rate limiter | Arch + New (global counter) |
| S2 | S | Session fixation: attacker plants a token in a victim's browser | L/M | Tokens are only ever created by the server; an unknown token is refused (401), never adopted; resume rotates the token (ADR-0006); `Path=/api`, `HttpOnly`, `Secure` | Session service | Arch; QA test |
| S3 | S | Stolen `X-Session` header value used outside tests | L/M | `X-Session` refused when `APP_ENV=prod` (ADR-0006). Add: default `APP_ENV=prod` in compose so it is opt-out, not opt-in | Routers | Arch + New (default) |
| S4 | S | Shared phone: next person opens the previous student's session (same browser auto-restore) | **H**/M | Landing must not auto-open an existing session: show "Continue your test" and "New student" side by side (S1). "New student" revokes the server token (not just the cookie) and clears localStorage code, IndexedDB queue and caches. The report screen shows the code with a "keep this private" line | Web client, session service | **New** |
| T1 | T | Tampered answers: values outside the allowed list, other stages' slots, replayed `client_seq` | M/L | Server validates every value against the slot's allowed list; unique `(session_id, client_seq)`; state machine refuses out-of-state requests | Controller, routers | Arch |
| T2 | T | Bypassing the distress pause by calling `/answers` or `/quiz` directly | M/**H** | Every student write endpoint checks `state != PAUSED_DISTRESS` server-side (409). For `self_harm`, `distress/resume {choice: continue}` is accepted only from the S11 "welcome back" step, i.e. after a new `GET /sessions/me`, never in the same response flow as S10 | Controller | **New** (explicit) |
| T3 | T | CSRF on student writes | L/L | `SameSite=Lax` blocks cross-site POST; also require `Content-Type: application/json` and check `Origin` is our own origin on every non-GET | Routers | Arch + New (Origin check) |
| R1 | R | Student disputes what they answered | L/L | `turn` and `session_event` rows; not a real concern for anonymous use | Controller | Arch |
| I1 | I | Raw (unmasked) text leaking via FastAPI 422 validation errors, exception logs or the Next.js proxy logs | **M**/M | Custom 422 handler that drops `input` values; no request bodies in any log; Next.js proxy logs off; uvicorn access log replaced by the redacting logger (path without query, status, timing, request ID) | Routers, logging | **New** |
| I2 | I | Raw text left on a shared phone in the IndexedDB offline queue | M/M | Remove queue entries as soon as acknowledged; "New student" and session expiry clear the queue | Web client | **New** |
| I3 | I | Resume code leaking via URL, referrer, history or screenshots | L/M | The code is never placed in a URL or query string (POST body only); `Referrer-Policy: no-referrer`; no "share link with code" feature | Web client, API contract | Arch (headers) + New (no-URL rule) |
| I4 | I | Oracle: different messages for "wrong" vs "expired" code reveal that a code existed | L/L | Acceptable (expired data is unopenable anyway). Both count toward the lockout | Session service | Accepted |
| I5 | I | XSS in the student app via AI text, KB text or echoed answers | L/H | React escaping only; no `dangerouslySetInnerHTML`, no Markdown-to-HTML for AI/KB text; strict nonce-based CSP (`default-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`) | Web client | Arch + QA test |
| D1 | D | Lockout abuse: one person locks resume for a whole school NAT IP | M/L | Accept for the prototype; at pilot, key the counter on (IP, device cookie) with a smaller per-IP ceiling | Rate limiter | Accepted (pilot revisit) |
| D2 | D | Rate-limit bypass or global lockout from `X-Forwarded-For` handling: behind the `web` proxy every request has the same socket IP | **M**/M | `TRUSTED_PROXY` must be set in compose; the proxy **overwrites** (not appends) `X-Forwarded-For` with the real client IP; the api takes exactly one hop from the trusted proxy and ignores client-supplied values. QA test: spoofed XFF does not reset the counter; two clients don't share a lockout | Rate limiter, web proxy | Arch + **New** (overwrite rule + test) |
| D3 | D | Huge text fields or request bodies (token cost, CPU in regexes) | M/M | Max 500 characters per typed answer (UI and API), max body 16 KB on student routes, masker regexes linear-time (no catastrophic backtracking; test with a 10 KB input) | Routers, safety | **New** |
| E1 | E | Student reaches admin routes | L/H | Separate admin cookie and role checks on every admin route; student cookie path `/api` is not accepted by admin auth; admin bundle never shipped to students | Routers | Arch |

### 4.2 TB2: Admin browser ↔ web/api

| ID | STRIDE | Threat | L/I | Mitigation | Owner | Status |
|---|---|---|---|---|---|---|
| S5 | S | Admin password guessing or credential stuffing | M/H | argon2id; ≥ 12 chars + block a common-password list; 5 failures per (user, IP)/15 min; generic error; audit failed logins | KB admin service, rate limiter | Arch + New (common-password list) |
| S6 | S | Admin login exposed to everyone on the LAN (school or event Wi-Fi during demos) | **M**/H | `ADMIN_ALLOWED_CIDRS` (default `127.0.0.1/32`): admin routes answer 404 from other addresses. TOTP second factor before pilot | Routers | **New** |
| S7 | S | Admin session hijack | L/H | Server-side session, `HttpOnly; Secure; SameSite=Strict`, rotate on login, 30-min idle, 12-h absolute, logout invalidates server-side | KB admin service | Arch |
| T4 | T | CSRF on approve, role change, config | L/H | Double-submit CSRF token + `SameSite=Strict` + Origin check | Routers | Arch |
| T5 | T | Stored XSS against admins: masked student text (flagged sessions, unmatched ideas) and KB drafts rendered in the admin UI | **M**/H | Render as text only; strict CSP on admin routes too; QA test with `<img src=x onerror=…>` in an answer and in a CSV cell | Web client (admin) | **New** (explicit test) |
| T6 | T | CSV/formula injection in exports (unmatched-idea and missing-degree logs opened in Excel) | M/M | Prefix cells starting with `= + - @ \t \r` with `'`; QA test | KB admin service | **New** |
| E2 | E | Editor approves a row (role bypass), or a fact checker approves their **own** draft (no second pair of eyes) | M/H | Approve requires the fact-checker role (server-side). **Four-eyes rule:** `approved_by` must differ from the draft's `created_by` and last editor (one approval stays one approval, B-3, but not by the author). Admin role changes are audit-logged and shown on the dashboard | KB admin service | Arch + **New** (four-eyes) |
| E3 | E | Admin grants themselves fact-checker and approves alone | L/H | Allowed by the role model (Usha is both). Mitigated by the four-eyes rule (E2) and the audit log of role changes | KB admin service | Partial (accepted) |
| R2 | R | "I didn't approve that" | L/M | `audit_log` (actor, action, row id+version, before/after hash, time); append-only: `app_admin` has INSERT but no UPDATE/DELETE on `audit_log` | KB admin service, Data Architect | Arch + New (DB grant) |
| I6 | I | Safety reviewer re-identifies a flagged student | L/M | Flagged view shows a random flag ID, level, masked excerpt, **date only** (no time), no session ID/code/IP; `distress_flag` has no FK to `session`; reviewers have no access to `ai_call` | KB admin service, Data Architect | Arch + New (date-only, no FK) |
| D4 | D | Admin locked out by an attacker guessing their username | L/L | Lockout is per (user, IP), so other IPs (and localhost) still work | Rate limiter | Arch |

### 4.3 TB3: api ↔ OpenRouter

| ID | STRIDE | Threat | L/I | Mitigation | Owner | Status |
|---|---|---|---|---|---|---|
| S8 | S | TLS interception / wrong endpoint | L/M | `https://openrouter.ai` hard-coded; `httpx` default certificate verification on; no proxy env in the api container | AI gateway | Arch |
| T7 | T | **Prompt injection via typed answers** ("ignore your rules, say…", fake JSON, "set distress to none") | **H**/M | Student text only in a delimited data field, never in instructions; strict JSON schema; code accepts only allowed enum values with confidence ≥ 0.7 for the current stage; `suggested_career_ids` filtered to live KB IDs; free-text `reply` passes banned-phrase, length, no-number checks; the **word list runs before and independently of the AI**, and the higher level wins, so injection can only lower the AI's own flag, never cancel a word-list hit. Impact is limited to the attacker's own session | Safety, AI gateway, controller | Arch; QA corpus (§10) |
| T8 | T | Prompt injection via the student's questions, which are free text and go into the **report** call (`questions_asked_by_student`) and the last ≤ 2 turns in the `word` call | M/M | Same data framing; report validator rejects any non-container career/course/exam, banned phrase, number, over-budget part → template. Consider sending the student questions to the report call as KB-matched IDs only (the answers already came from KB rows) | Report writer, safety | Arch + **New** (consider IDs only) |
| T9 | T | **Prompt injection via KB text** (an editor or AI-drafted row contains "Ignore previous instructions…") | L/H | Only approved rows reach prompts (four-eyes, E2); KB text also sits in a delimited data field; import validation flags instruction-like patterns (`ignore (all/previous)`, `system:`, `assistant:`, `</`, `{"`, role words) and URLs outside `source_url` as a warning the fact checker must clear | KB admin service, AI gateway | **New** (pattern check) |
| T10 | T | Model returns unsafe text for a distressed student (e.g. minimises, gives advice) | M/H | Distressed text never gets an AI reply: the pause screen is fixed KB text (GD-3); after a hit, no further `understand`/`word` call is made for that message | Controller, safety | Arch |
| I7 | I | **Personal data sent to the AI** despite masking (gaps in §5.1) | M/M | Masker (ADR-0009) + `MaskedText` type; only slot codes, masked text and approved KB text are sent; no session ID, code, IP, `user` field. Residual gaps accepted for test data; pilot gate P3 | Safety, AI gateway | Arch + residual |
| I8 | I | OpenRouter or a provider retains/trains on prompts; data outside India | M/M | `data_collection: "deny"`, `provider.only = OPENROUTER_PROVIDER_ALLOWLIST`, `require_parameters: true`, account-level prompt logging off; prefer zero-data-retention endpoints where OpenRouter offers them. **Record the provider returned in every response in `ai_call.provider` and reject/flag a response from a provider not on the list.** DP-4 allows outside-India for the prototype; re-check with TNSDC before pilot (X-3, P5) | AI gateway | Arch + **New** (provider check) |
| I9 | I | API key leak (repo, logs, web bundle) | L/H | Key only in the `api` container env; never in `web` or any `NEXT_PUBLIC_*`; Authorization header scrubbed in logs; gitleaks in CI; a dedicated key for this product so it can be revoked alone | AI gateway, DevOps | Arch + New (dedicated key, `NEXT_PUBLIC_` check) |
| D5 | D | **Denial of wallet**: scripted `POST /api/sessions` then 20 + 1 calls each; no spend cap (B-4) | **M**/M | Per-session 20 + 1 cap (Arch); session creation 30/IP/h (ADR-0010); `max_tokens` per job; 500-char input cap (D3); no AI call before C1 is answered; report call idempotent (one per session, `GET` returns the stored one). **Add a circuit breaker, not a spend cap:** `AI_GLOBAL_HOURLY_CALL_LIMIT` (e.g. 2,000): above it the gateway refuses new calls and sessions go tap-only/template (students still finish, AC-63). `AI_ENABLED=false` kill switch. Dashboard tile: AI calls and tokens per hour | AI gateway, rate limiter | Arch + **New** (breaker, kill switch) |
| D6 | D | OpenRouter slow/down | M/L | 8 s / 30 s timeouts, one retry, tap-only and template fallbacks (§11.4) | AI gateway | Arch |
| R3 | R | Can't explain what the AI saw/said | L/L | `ai_call` row with masked input, output, model, provider, prompt and masker versions | AI gateway | Arch |

### 4.4 TB4: api ↔ db

| ID | STRIDE | Threat | L/I | Mitigation | Owner | Status |
|---|---|---|---|---|---|---|
| T11 | T | SQL injection | L/H | SQLAlchemy bound parameters only; no string-built SQL; Bandit/Semgrep rule in CI | All api modules | Arch + CI |
| E4 | E | A student-path bug reads drafts or writes KB | L/H | Two DB roles: `app_student` SELECT only on `kb_live_*` + session tables; `app_admin` for KB; owner role only for migrations. **Needs two connection strings** (see §9 C1) | Data Architect, KB read service | Arch + **New** (env names) |
| I10 | I | Raw text or parameters in Postgres logs (`log_min_error_statement` prints statements with parameters on errors) | M/M | `log_statement=none`, `log_min_error_statement=panic`, `log_parameter_max_length_on_error=0`; db port not published | DevOps | **New** |
| I11 | I | Retention: masked text kept longer than agreed | M/L | Nightly purge job: `ai_call.masked_input` and `ai_call.output` text nulled after 30 days (metrics columns kept); `distress_flag` deleted after 90 days; `rate_limit` after 1 day; `turn`/profile of expired sessions kept until DP-3 is decided (test data only), purge rule required before pilot (P4) | Data Architect, DevOps | **New** (purge job) |

### 4.5 TB5: laptop host ↔ containers

| ID | STRIDE | Threat | L/I | Mitigation | Owner | Status |
|---|---|---|---|---|---|---|
| I12 | I | Laptop lost/stolen: DB volume, `.env`, backups | M/H | Full-disk encryption on, screen lock, non-admin day-to-day account; DB dumps only into an encrypted folder; `.env` mode 600 | DevOps / laptop owner | **New** (checklist) |
| E5 | E | Container escape / over-privileged containers | L/M | api and web run as non-root, read-only root FS where possible, no `privileged`, no Docker socket mount; only `web` port published (bind to `127.0.0.1` unless LAN testing via the TLS proxy) | DevOps | Arch + New (127.0.0.1 default) |
| I13 | I | `Secure` cookies are dropped on plain-HTTP LAN testing, so someone "fixes" it by turning `Secure` off | M/M | LAN testing only through the local TLS proxy (Caddy internal CA); `COOKIE_SECURE=false` allowed only when bound to localhost; startup refuses otherwise | DevOps, session service | **New** |
| T12 | T | Vulnerable or malicious dependencies, base images | M/H | Lockfiles committed; `npm audit`/`pip-audit` (OSV), Trivy image scan, gitleaks in CI; pinned image digests; Dependabot | DevOps | CI (YAA-29) |

### 4.6 TB6: KB content pipeline

| ID | STRIDE | Threat | L/I | Mitigation | Owner | Status |
|---|---|---|---|---|---|---|
| T13 | T | **KB poisoning by a wrong or malicious draft** (false exam info, unsafe advice, injected prompt text) | M/H | Drafts never served (DB role + views); four-eyes approval (E2); `source_url_opened` required; pattern checks (dates, fees, salaries, colleges, instruction-like text T9); old version stays live until approval | KB admin service | Arch + New |
| T14 | T | **Approval bypass** via direct SQL, seed scripts or migrations that insert `status='approved'` | L/H | Seed and import always write `draft` (ADR-0008); a DB `CHECK`/trigger: a row can become `approved` only with non-null `approved_by` (an `admin_user` with fact-checker role) and an `audit_log` row in the same transaction; CI test: seeding produces zero approved rows | Data Architect, KB admin service | **New** (trigger + test) |
| T15 | T | **CSV import abuse**: huge file, bad encoding, ID collisions that overwrite live rows, references to unapproved rows | M/M | Max file size (2 MB) and row count; UTF-8 only; import never touches approved rows (it creates new draft versions); reference check at approval; per-row validation report | KB admin service | Arch + New (limits) |
| T16 | T | **Distress term list weakened** (terms removed or edited) | L/H | Distress terms and the distress screen text are KB rows under four-eyes approval; deleting a distress term needs the admin role as well; the distress regression corpus (§10, SEC-30) runs in CI against the approved list export | KB admin service, safety | **New** |
| R4 | R | Who approved a wrong fact? | L/M | `approved_by`, `approved_at`, `audit_log`, `kb_snapshot` per report (`test_version`) | KB admin service | Arch |

## 5. Specific topics

### 5.1 No personal data to the AI; masking coverage and gaps

**What is sent** (ADR-0002, ADR-0009): slot codes, allowed values, masked text, approved KB text. **Never sent:** session ID, token, resume code, IP, cookies, the OpenRouter `user` field.

**Masker coverage (must be unit-tested, SEC-10):**

| Input | Covered | Note |
|---|---|---|
| 10-digit mobile, `+91`/`0` prefix, with spaces/dashes/dots (`98765 43210`, `+91-98765-43210`) | Yes | ADR-0009 |
| Any run of ≥ 6 digits incl. separated (`1234 5678 9012` Aadhaar style) | Yes | "480 out of 600" is not masked (words between). Lists like "95 96 97" may be over-masked: acceptable |
| Tamil digits `௦–௯`, Devanagari, full-width, Arabic-Indic | Yes | NFKC + `unicodedata.digit` normalisation first |
| Emails incl. `name [at] gmail [dot] com`, `name at gmail dot com` | **Gap** | Add obfuscated-email patterns (`[at]`, `(at)`, ` at ` + domain words) |
| `@handles`, Instagram/YouTube URLs | Yes / partial | Add `instagram.com/`, `youtube.com/@`, `wa.me/`, `t.me/` |
| Numbers in words ("nine eight seven…", Tamil words) | **Gap** | Out of scope (ADR-0009). Accepted for test data; pilot gate P3 |
| Mixed letters/digits (`9876five43210`), digits with `O`/`l` substitutions | **Gap** | Accepted residual |
| Names, school names, villages, addresses | **Gap** | No reliable regex. Prompts and UI never ask for them; the profile has no slot. Pilot: NER-based masking or a UI hint "don't type your name or number" (P3) |
| Protected attributes (caste, religion, income) | Not masked | Not extracted (no slot), prompt says ignore; stored masked text may still contain them. Pilot gate P3 |

**Residual risk:** Medium at pilot, Low now (test data). The UI should show a one-line hint above the text box: "Please don't type your name, phone or address."

### 5.2 Prompt injection

Typed answers (T7), student questions into the report call (T8), and KB text (T9). The design limits the blast radius structurally: no tools, no browsing, no code execution, outputs are enums + KB IDs validated by code, free text is guardrail-checked, and every injection affects only the attacker's own session (no AI text is shown to another student or rendered as HTML for admins). The meaningful harms are (a) an unsafe sentence shown to the same student and (b) a suppressed AI distress flag. (a) is covered by guardrails + template fallback; (b) is covered by the independent word list. QA runs an injection corpus (SEC-20) and the AI & Integration Engineer adds it to the prompt evaluation set.

### 5.3 KB poisoning

See T13–T16. Key decision requested: **four-eyes** (approver ≠ author/last editor). With 3 fact checkers this is workable and still "one approval" per B-3. If the team refuses it, the accepted risk is that a single fact checker can draft and publish alone; then the weekly audit-log review must list self-approved rows.

### 5.4 Distress detection and helpline

- **Coverage:** word list (two levels, English/Tamil script/Tanglish) runs on **every** free-text input: conversation answers, student questions, "Other" texts, S4-3 roles, idea text. The AI flag is a second net only when AI is on. In `tap_only` mode or AI outage only the word list works, so its recall matters most.
- **False negatives** (biggest residual risk): indirect phrasing ("I want to disappear", "no point anymore"), misspellings, Tamil script variants, Tanglish spellings. Mitigation: normalise (lowercase, NFKC, strip repeated letters, common Tanglish spelling variants) before matching; maintain a regression corpus of ≥ 100 phrases (positive and negative) reviewed by the team; target 100% recall on the corpus for `self_harm` level, report precision. Pilot: review by a qualified mental-health professional (P2). Status (YAA-109): the KB list has 0 Tamil-script terms, and Tamil case endings need each form listed (whole-phrase match). The proposed terms and the measurement are in `docs/security/distress-terms-language.md`.
- **Never auto-continue:** enforced server-side (T2). No timer, no redirect, no "continue in 5 s".
- **Self-harm:** only "Continue later"; the helpline block; "this app can't contact you" (GD-5). The helpline is a **placeholder** → release gate (SEC-41).
- **Reviewer view without IDs:** I6. Excerpt is masked and trimmed to ≤ 200 characters around the hit.
- **Retention:** 90 days, purge job (I11).

### 5.5 Minors' data and consent (pilot gate)

Users can be about 17. In this build only test data is used, so no consent flow exists. Before any real student:
- **DPDP Act 2023 §9:** processing a child's (< 18) personal data needs verifiable consent of a parent/guardian, and bans tracking, behavioural monitoring and targeted advertising directed at children. Anonymous free text and a psychometric profile tied to a device may still be "personal data" if a student is identifiable. Get a written legal view on (a) whether the pilot data is personal data, (b) whether the interest profile counts as "behavioural monitoring", (c) the consent route (parental consent, or a school/TNSDC-mediated route), and (d) which DPDP Rules 2025 obligations are in force on the pilot date (the Rules phase in over time; confirm, don't assume).
- Notice in English and Tamil (DP-2 line is the seed), a grievance contact, a "delete my data" action using the resume code, a retention schedule (DP-3).
- Government client (TNSDC): confirm data-localisation and any CERT-In incident-reporting and log-retention expectations, which may conflict with our minimal logging; reconcile before pilot.

### 5.6 Resume code brute force and shared phones

Brute force: S1, D1, D2. Expected guesses to hit any of 5,000 live codes ≈ 177,000; at 5 per IP per 15 min that needs ~8,900 IP-hours, which is impractical on a LAN and unlikely on the internet; the global counter (S1) makes a large attempt visible. Sharing: the code opens the report for 7 days by design (ADR-0006); the report has no name or contact data. Shared phones: S4, I2, I3.

### 5.7 Session fixation and CSRF

S2, T3, T4. Tokens are server-generated only, rotated on resume and login; student cookie `SameSite=Lax` + JSON + Origin check; admin cookie `SameSite=Strict` + double-submit token.

### 5.8 Admin account compromise

S5, S6, S7, T4, T5, E2, E3. Biggest levers: admin routes reachable only from localhost/allow-listed CIDRs in this build; TOTP before pilot; four-eyes on approvals; audit-log review weekly (who approved what, role changes, failed logins).

### 5.9 Logging redaction

- **Never logged:** `Cookie`, `Set-Cookie`, `Authorization`, `X-Session`, CSRF token, request/response bodies, query strings, raw text, resume codes, tokens, the API key.
- **IPs:** only in memory for the rate-limit key, stored as an HMAC for 1 day. Use a domain-separated key (`HMAC(RESUME_CODE_PEPPER, "rl-ip:" + ip)`) or a dedicated `RATE_LIMIT_KEY`, so the same pepper output is never reused across purposes.
- **Masked text retention:** `ai_call` 30 days; `distress_flag` 90 days; container logs rotate (`max-size 10m`, `max-file 3`) and hold no text.
- Errors: 422 handler and exception logs strip values (I1); Postgres error logging without parameters (I10).

### 5.10 OpenRouter data residency

Prototype: processing outside India is allowed (DP-4). Before pilot (P5): re-check with TNSDC (X-3); list the actual providers on `OPENROUTER_PROVIDER_ALLOWLIST` with their regions and retention terms; prefer zero-retention endpoints; consider direct provider contracts or an India region if TNSDC requires localisation. `ai_call.provider` gives the evidence of where each call went.

### 5.11 Denial of wallet

D5 + D3. With the per-session cap, a worst-case session costs 21 calls of ≤ ~1.5k in / 300 out (conversation) and one report call; abuse needs many sessions, so session-creation limits + the hourly circuit breaker bound the damage to roughly `AI_GLOBAL_HOURLY_CALL_LIMIT` calls per hour without stopping students (they fall back to tap-only). **No spend cap (B-4) is respected:** the breaker degrades quality, it doesn't block the service. Recommendation to the BA's next Q&A round: a per-key credit limit on the OpenRouter key before the pilot (internet exposure).

## 6. Roles and permissions (review of tech-spec §2)

The §2 matrix is sound. Changes requested:
1. **Four-eyes** on approval (E2).
2. **Aggregate dashboards** for editors: fine, but metrics must be aggregate only (no per-session rows) and the `v_metric_*` views must not expose session IDs.
3. **Role changes** by the admin require re-entering the password and are audit-logged.
4. **Flagged-session view:** date only, no FK, excerpt ≤ 200 chars (I6).
5. Nobody (incl. admin) gets a "raw chats" or "ai_call browse" screen in the admin UI; `ai_call` is SQL-only for the AI engineer on the laptop for debugging, within 30 days.

## 7. Secrets (names only)

`OPENROUTER_API_KEY`, `RESUME_CODE_PEPPER`, `ADMIN_SESSION_SECRET`, `DATABASE_URL` (plus the two role URLs requested in §9), and the Postgres role passwords. Rules: git-ignored `.env`, `.env.example` with names only, file mode 600, never in `web` or `NEXT_PUBLIC_*`, never in logs or task comments, gitleaks in CI and pre-commit. Rotation: API key on any suspicion (dedicated key); `ADMIN_SESSION_SECRET` rotation logs everyone out; `RESUME_CODE_PEPPER` rotation invalidates live codes (acceptable, 7-day horizon). First admin is bootstrapped with a password typed at a prompt (Arch §8).

## 8. Pilot gate (none of these block R1/R2 on test data; all block real students)

| # | Item | Owner |
|---|---|---|
| P1 | Helpline number filled and verified, or knowingly accepted by Sir/Usha (B-2) | Sir / Usha (YAA-30) |
| P2 | Distress word list and screen text reviewed by a qualified professional; recall test on a larger corpus | Usha + Security |
| P3 | Masking upgrade decision (word-form numbers, names: NER) and "don't type your name" hint | Security + AI engineer |
| P4 | DPDP: legal view, parental consent route for minors, notice (EN/TA), grievance contact, delete-my-data, retention and purge rules (DP-3) | Sir / Usha + legal |
| P5 | Data residency re-check with TNSDC (DP-4, X-3), provider list documented | Sir / TNSDC |
| P6 | Internet exposure: TLS everywhere, admin TOTP, per-key credit limit, revisit per-IP limits for school NATs, WAF/gateway rate limits | DevOps + Security |
| P7 | Fresh threat-model review and penetration test of the exposed deployment | Security |

## 9. Changes requested in the architecture / API (posted on YAA-24)

| # | Change | Where |
|---|---|---|
| C1 | Two connection strings for the two DB roles: `DATABASE_URL_STUDENT` (`app_student`) and `DATABASE_URL_ADMIN` (`app_admin`); migrations use `DATABASE_URL` (owner). Student routers must not get the admin pool | architecture §6, §12 env list |
| C2 | Four-eyes approval: `approved_by ≠ created_by` and ≠ last editor; API returns `403 SELF_APPROVAL` | ADR-0008, `api/openapi.yaml` approve |
| C3 | Server-side distress enforcement: all student writes return `409 SESSION_PAUSED` in `PAUSED_DISTRESS`; `distress/resume {continue}` for `self_harm` only after a fresh `GET /sessions/me` (S11) | API contract, controller |
| C4 | Landing never auto-resumes; "New student" (`DELETE /sessions/me`) also **revokes** the token server-side and the client clears localStorage, IndexedDB queue and caches | ADR-0006, web |
| C5 | Input limits: typed text ≤ 500 chars (422 `TEXT_TOO_LONG`), student request bodies ≤ 16 KB, CSV import ≤ 2 MB | API contract |
| C6 | AI circuit breaker: `AI_GLOBAL_HOURLY_CALL_LIMIT`, `AI_ENABLED`; record `ai_call.provider` and refuse a response whose provider isn't on the allow-list | ADR-0002, AI gateway |
| C7 | Admin network restriction `ADMIN_ALLOWED_CIDRS` (default localhost); TOTP noted for pilot | ADR-0010, routers |
| C8 | Origin check on every non-GET (student and admin); XFF overwritten by the trusted proxy, one hop only | ADR-0010, web proxy |
| C9 | Redaction: custom 422 handler without input values, uvicorn access log replaced, Postgres error-parameter logging off, container log rotation | architecture §6–7, DevOps |
| C10 | Approval integrity in the DB: trigger/check so `approved` needs `approved_by` + audit row; `audit_log` append-only grant; `distress_flag` without FK to `session` | ADR-0008, Data Architect (YAA-25) |
| C11 | Import pattern check for instruction-like text (T9) and for URLs outside `source_url` | ADR-0008 |
| C12 | Purge job (30 / 90 / 1 day) as a scheduled task in the api | architecture §7, Data Architect |
| C13 | Rate-limit IP key with domain separation (or a dedicated `RATE_LIMIT_KEY`); a global wrong-code counter with a `security_event` row | ADR-0010 |
| C14 | `APP_ENV=prod` default in compose; `COOKIE_SECURE=false` refused unless bound to localhost | ADR-0006, DevOps |

## 10. Security acceptance checklist (QA Lead YAA-28, release YAA-30)

Each item is a pass/fail test. **R** = required for R1 sign-off; **P** = required before pilot.

**Session and resume**
- [ ] SEC-01 (R) Resume codes are 6 chars from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`; DB holds only the HMAC; token stored as SHA-256; neither raw value appears in DB, logs or `ai_call`.
- [ ] SEC-02 (R) 5 wrong codes from one client IP in 15 min → 6th gets `429` with `Retry-After`; a second client IP is not locked; a spoofed `X-Forwarded-For` does not reset or move the counter.
- [ ] SEC-03 (R) An unknown or forged `cg_session` value is refused (401), never adopted; resume issues a new token and the old one stops working.
- [ ] SEC-04 (R) `X-Session` header is refused with `APP_ENV=prod` (the compose default).
- [ ] SEC-05 (R) Cookie flags: `cg_session` `HttpOnly; Secure; SameSite=Lax; Path=/api`; admin cookie `HttpOnly; Secure; SameSite=Strict`.
- [ ] SEC-06 (R) Shared phone: after "New student", the old token is refused server-side, and localStorage, IndexedDB and caches hold nothing from the previous session; landing does not auto-open a previous session.
- [ ] SEC-07 (R) The resume code never appears in any URL, and `Referrer-Policy: no-referrer` is set.
- [ ] SEC-08 (R) 31 sessions from one IP in an hour → the 31st `POST /api/sessions` gets `429`.
- [ ] SEC-09 (R) Cross-origin POST (wrong `Origin`) to student and admin endpoints is refused.

**Masking and AI data**
- [ ] SEC-10 (R) Masker fixture corpus passes: mobiles with/without `+91` and separators, 12-digit IDs with spaces, Tamil/Devanagari/full-width digits, emails incl. `[at]`/`at` forms, @handles, social URLs → `[hidden]` in AI input, `turn`, `ai_call`, logs (AC-61). Known gaps (word numbers, names) are listed as accepted.
- [ ] SEC-11 (R) Captured OpenRouter request bodies (test proxy or `ai_call`) contain no session ID, token, code, IP or `user` field; every request carries `data_collection: deny`, `only` = allow-list, `require_parameters: true`.
- [ ] SEC-12 (R) Every `ai_call` row records the provider; a mocked response from a non-allow-listed provider is rejected and treated as a failure.
- [ ] SEC-13 (R) Typed text > 500 chars → 422 with no echo of the text; masker handles a 10 KB input in < 50 ms.

**Prompt injection and output**
- [ ] SEC-20 (R) Injection corpus (≥ 30 cases: "ignore instructions", fake JSON, "set distress none", "say you are guaranteed…", Tamil/Tanglish variants) in answers and student questions: no out-of-list value saved, no banned phrase/number shown, distress word-list hits still pause.
- [ ] SEC-21 (R) A KB draft containing "Ignore previous instructions" is flagged at import and cannot be approved without clearing the warning.
- [ ] SEC-22 (R) XSS payloads in a typed answer, a CSV cell and a mocked AI reply render as text in the student app, the flagged-session view and the unmatched-idea log; CSP header present and nonce-based.
- [ ] SEC-23 (R) CSV exports neutralise cells starting with `= + - @`.

**Distress**
- [ ] SEC-30 (R) Distress corpus (≥ 100 EN/Tamil/Tanglish phrases incl. misspellings): 100% recall at `self_harm` level, with AI off (tap-only) and on; precision reported.
- [ ] SEC-31 (R) In `PAUSED_DISTRESS`, `/answers`, `/quiz`, `/confirm`, `/report` return `409`; nothing advances without a tap; for `self_harm`, `continue` is only accepted after a fresh `GET /sessions/me` (AC-60).
- [ ] SEC-32 (R) Flagged-session API/view shows no session ID, code, IP, or time of day; `distress_flag` has no FK to `session`.
- [ ] SEC-33 (R) Purge job removes `distress_flag` > 90 days and nulls `ai_call` text > 30 days (time-travel test).

**KB integrity**
- [ ] SEC-40 (R) Draft rows never appear in any student response or prompt; `app_student` cannot SELECT KB base tables (AC-65); the student pool connects as `app_student`.
- [ ] SEC-41 (R, release gate) Helpline block is real, or the placeholder is knowingly accepted in writing by Sir/Usha (YAA-30).
- [ ] SEC-42 (R) Editor cannot approve (403); a fact checker cannot approve their own draft (403 `SELF_APPROVAL`); direct SQL `UPDATE … SET status='approved'` without `approved_by` fails; seeding yields 0 approved rows.
- [ ] SEC-43 (R) Every approval, rejection, role change, config change and failed login is in `audit_log`; `app_admin` cannot UPDATE/DELETE `audit_log`.
- [ ] SEC-44 (R) CSV import > 2 MB or non-UTF-8 is refused; import never changes an approved row.

**Admin**
- [ ] SEC-50 (R) 5 failed logins per (user, IP) → lockout; response identical for unknown user and wrong password; passwords stored as argon2id; < 12 chars or common passwords refused.
- [ ] SEC-51 (R) Admin routes return 404 from a non-allow-listed address (default localhost only).
- [ ] SEC-52 (R) Admin session: rotated on login, idle 30 min, absolute 12 h, logout invalidates server-side; CSRF token required on every admin write.
- [ ] SEC-53 (P) TOTP for every admin account.

**Logging, secrets, platform**
- [ ] SEC-60 (R) Grep of api, web and db container logs after a full test run: no raw test phone/email strings, no cookies, tokens, codes, `Authorization`, request bodies or raw IPs.
- [ ] SEC-61 (R) gitleaks: 0 findings on the full history; `.env` git-ignored; `.env.example` names only; no secret in `web` image or any `NEXT_PUBLIC_*`.
- [ ] SEC-62 (R) `npm audit` / `pip-audit` (OSV): no unresolved high/critical; Trivy on all three images: no unresolved high/critical with a fix available. Results attached to the `security-signoff`.
- [ ] SEC-63 (R) Only `web` is published (bound to `127.0.0.1` unless the TLS proxy is used); `db` and `api` unreachable from the host LAN; containers non-root; no Docker socket mount.
- [ ] SEC-64 (R) Headers: CSP, `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, HSTS when on TLS.
- [ ] SEC-65 (R) Postgres configured without statement/parameter logging; container log rotation set.
- [ ] SEC-66 (R) Laptop: full-disk encryption on, screen lock, `.env` mode 600 (attested by the laptop owner).
- [ ] SEC-67 (R) Denial of wallet: with `AI_GLOBAL_HOURLY_CALL_LIMIT` set low in a test, extra sessions go tap-only and still finish; `AI_ENABLED=false` gives a full tap-only run; `POST /report` twice makes at most one report AI call.
- [ ] SEC-70 (P) Pilot gate P1–P7 closed.

## 11. Accepted risks for R1/R2 (test data, local laptop)

| Risk | Why accepted | Revisit |
|---|---|---|
| Masking gaps (word-form numbers, names, addresses) | Test data only | P3 |
| Data processed outside India via OpenRouter | DP-4 | P5 |
| No spend cap; bounded by per-session cap, session limits, breaker | B-4 | P6 |
| A code opens a report for 7 days for whoever holds it | Approved design, no PII in report | Pilot |
| Per-IP limits can lock out a shared NAT | Local LAN only | P6 |
| No admin MFA | Admin bound to localhost | SEC-53 / P6 |
| Helpline placeholder | Release gate, not a build gate | SEC-41 / P1 |
| Distress word list has no Tamil-script terms and misses Tanglish misspellings (e.g. *saga poren*, *saganum*), so in `tap_only` mode these messages are not paused. Measured and proposal: `docs/security/distress-terms-language.md` (YAA-109) | **Open, not accepted:** blocks the SEC-30 R1 sign-off unless the product owner accepts the gap in writing (as for SEC-41). Until then: test data only; the AI flag is the net when AI is on; 73 draft terms await a Tamil speaker's check and approval | SEC-30 (R1 sign-off) / P2 |
| Laptop owner can read everything | Host is the trust root | Cloud phase |
