# API contract

Solution Architect · YAA-24 · 18 Dec 2026 · v1.0

**The contract is [`api/openapi.yaml`](../api/openapi.yaml)** (OpenAPI 3.1, lint-clean with Redocly). This page summarises it and maps every endpoint to the tech-spec FRs. Any change after the build starts needs a new ADR and CTO approval.

## Principles
1. **The server owns the flow.** Every student endpoint returns a `SessionView` `{state, mode, messages[], step, progress, last_seq, expires_at}`, and the client renders `step` by `kind` (`welcome_back`, `question`, `clarifier`, `clarity`, `confirmation`, `quiz_item`, `tie_breaker`, `reality_check`, `building`, `report`, `distress`, `expired`). No thresholds live in the client (ADR-0003).
2. **Idempotent, ordered writes:** every student write carries a `client_seq`. A replay returns the stored response, and a gap gives `409 SEQ_GAP {expected_seq}` (ADR-0012).
3. **Never auto-continue:** resume, welcome-back and distress all return a step that needs a tap (`POST /continue` or `/distress/resume`) (FR-06).
4. **No personal data in any request or response.** Free text is accepted only in `AnswerRequest.text` (≤ 500 chars) and is masked server-side before use.
5. **Field names follow tech spec §5:** slot codes (`education.group`, `idea`, …), allowed values (§6.1), profile, and container (§5.3). The KB `data` objects follow the YAA-25 data model.
6. **Errors:** `{error: {code, message, details?, request_id}}`. The codes are `UNAUTHENTICATED`, `FORBIDDEN`, `NOT_FOUND`, `INVALID_CODE`, `SESSION_EXPIRED` (410), `RESUME_LOCKED` (429 + Retry-After), `RATE_LIMITED`, `STATE_CONFLICT` (409 + current view), `SEQ_GAP`, `ALREADY_DECIDED`, `SESSION_PAUSED` (423), `VALIDATION_ERROR` (422), `PAYLOAD_TOO_LARGE` and `INTERNAL`.
7. **Pagination:** admin lists use `cursor` + `limit` (≤ 100) → `next_cursor`.

## Auth

| Surface | Mechanism |
|---|---|
| Student | `cg_session` cookie (HttpOnly, Secure, SameSite=Lax, Path=/api) holding an opaque 256-bit token, stored as a SHA-256 hash. `X-Session` header is for tests only. Resume code: 6 chars, HMAC-peppered, 5 wrong per IP per 15 min → 15-min lockout (ADR-0006, ADR-0010). |
| Admin | `cg_admin` server-side session cookie (SameSite=Strict, 30-min idle) + `X-CSRF-Token` on unsafe methods. argon2id passwords (≥ 12 chars), login lockout of 5 per account+IP per 15 min. Roles: `editor`, `fact_checker`, `safety_reviewer`, `admin` (`x-roles` on each operation, per tech spec §2). |

## Endpoint → FR map

| Endpoint | Auth | Serves |
|---|---|---|
| `GET /api/health` | none | ops; versions for `test_version` |
| `POST /api/sessions` | none (rate-limited 30/h/IP) | FR-01, FR-04 |
| `POST /api/sessions/resume` | none (rate-limited) | FR-03, FR-04, FR-06, AC-02–04 |
| `GET /api/sessions/me` | student | FR-03, FR-06 |
| `DELETE /api/sessions/me` | student | FR-05, AC-06 |
| `POST /api/sessions/me/continue` | student | FR-06 |
| `POST /api/sessions/me/answers` | student | FR-10–19, FR-21, FR-50, FR-51, FR-56; AC-10–24, AC-26, AC-60–63 |
| `POST /api/sessions/me/confirm` | student | FR-19, FR-20; AC-24, AC-25 |
| `GET /api/quiz` | none (cacheable, ETag) | FR-30, FR-02 (offline) |
| `POST /api/sessions/me/quiz` | student | FR-30–33; AC-05, AC-30–33 |
| `POST /api/sessions/me/report` | student | FR-40–46, FR-55; AC-40–47, AC-84–86 |
| `GET /api/sessions/me/report` | student | FR-03, FR-48, FR-49; AC-03, AC-49, AC-50 |
| `POST /api/sessions/me/ratings` | student | FR-11, FR-47; AC-11, AC-48 |
| `POST /api/sessions/me/nudge` | student | FR-49 |
| `POST /api/sessions/me/distress/resume` | student | FR-06, FR-50, §4.7; AC-60 |
| `POST /api/admin/login`, `/logout`, `GET /me`, `POST /password` | admin | §11.3 admin auth |
| `GET/POST /api/admin/kb/{table}` | editor, fact_checker, admin | FR-53, FR-54 |
| `GET/PUT /api/admin/kb/{table}/{id}` | editor, fact_checker, admin | FR-53 (edit = new draft, KB-4); AC-64 |
| `POST /api/admin/kb/{table}/{id}/versions/{v}/approve` | **fact_checker** | FR-53, B-3, KB-1; AC-64, AC-65 |
| `POST …/reject` | **fact_checker** | FR-53 |
| `POST /api/admin/kb/import` | editor, fact_checker, admin | FR-53, §6.10 step 1 |
| `GET /api/admin/audit-log` | fact_checker, admin | KB-2 |
| `GET /api/admin/logs/{unmatched-ideas\|missing-degrees}` | editor, fact_checker, admin | FR-52, KB-9; AC-24, AC-85 |
| `GET /api/admin/flagged-sessions`, `POST …/{flag_id}/review` | safety_reviewer, admin | GD-4, §11.2 |
| `GET/POST /api/admin/users`, `PUT /api/admin/users/{username}` | admin | KB-2 (≤ 5 users) |
| `GET/PUT /api/admin/config` | admin | FR-10 (`release`), helpline block id |
| `GET /api/admin/metrics` | all admin roles | FR-57, MS-1…MS-5, §10.3; AC-67 |

## Differences from tech spec §9 (by design)

| Spec | Contract | Why |
|---|---|---|
| `POST /api/sessions` returns `session_id` | Returns `resume_code`, `expires_at` and `view`; the session token goes only in an HttpOnly cookie | The token never reaches JS, which limits XSS theft (ADR-0006) |
| Approve/reject on `/{table}/{id}` | `/{table}/{id}/versions/{version}/approve` | Approving an exact draft version avoids approving a row edited after review |
| — | Added `POST /continue`, `POST /nudge`, `GET /admin/me`, `/admin/password`, `/admin/audit-log`, `/flagged-sessions/{id}/review`, `GET /api/health` | Needed for FR-06, FR-49, CSRF, first-login setup without a password in any file, KB-2 audit, GD-4 review, and ops |
| `distress/resume` choices `continue \| start_fresh` | Adds `later` | "Continue later" on the distress screen must be recordable without continuing |

## Example: a typed answer with multi-slot fill (AC-12)

Request `POST /api/sessions/me/answers`
```json
{"client_seq": 3, "slot": "stage", "input": "text", "text": "12th, bio maths. I want to be a doctor"}
```
Response `200`
```json
{"state": "CLARITY_BEFORE", "mode": "ai", "release": "R1",
 "messages": [],
 "step": {"kind": "clarity", "slot": "clarity_before", "text": "How clear are you about your next step?",
          "options": [{"value":"1","label":"1"},{"value":"2","label":"2"},{"value":"3","label":"3"},{"value":"4","label":"4"},{"value":"5","label":"5"}],
          "allow_text": false, "allow_skip": true},
 "progress": {"questions_used": 1, "max_questions": 12},
 "last_seq": 3, "expires_at": "2026-12-25T10:00:00Z"}
```
Server side: `stage = studying_12th`, `education.group = maths_bio` and `idea.text = "doctor"` are saved, with matches `[CA_DOCTOR]`. C2 and C3 are now skipped. After the clarity tap, the next question is C4 (`idea.source`).

## Generated artefacts (build phase)
- FastAPI Pydantic models must match `api/openapi.yaml`. CI diffs the generated `/openapi.json` against the contract (schemathesis or an equivalent contract test, YAA-28).
- The web client generates its TS types from the contract (`openapi-typescript`).
