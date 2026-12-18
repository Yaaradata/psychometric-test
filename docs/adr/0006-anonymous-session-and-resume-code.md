# ADR-0006: Anonymous session token and resume code

Status: Accepted · 18 Dec 2026

## Context
There is no login and no personal data (DP-1, A-4). Students must resume within 7 days of the last activity on the same browser, or on any browser using a 6-character code (FR-01–04). Shared phones are common (FR-05).

## Decision
- On `POST /api/sessions`: create `session.id` (UUIDv4, internal only), a **session token** (32 random bytes, base64url) and a **resume code** (6 chars from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, generated with `secrets`).
- Store `token_hash = sha256(token)` and `resume_code_hash = HMAC-SHA256(RESUME_CODE_PEPPER, code)`. Neither raw value is ever stored or logged. The code is returned once in the create response and shown on screen. The client may keep it in localStorage for the "your code" reminder; it is not a secret against the device owner.
- The token goes in the cookie `cg_session` (`HttpOnly; Secure; SameSite=Lax; Path=/api`), with `X-Session` accepted for automated tests only (disabled when `APP_ENV=prod`).
- **Expiry:** `expires_at = last_activity_at + 7 days`, sliding on every write. After expiry the token, code and report are refused (`410 SESSION_EXPIRED`). The state becomes `EXPIRED`.
- **Resume by code:** `POST /api/sessions/resume {code}` → a new token is issued (the old token is revoked by rotating `token_hash`). It is rate-limited (ADR-0010). The response always requires a "Continue" tap (FR-06).
- **Collision:** a unique index on `resume_code_hash` among non-expired sessions; regenerate on conflict.
- **New student:** `DELETE /api/sessions/me` clears the cookie and drops the browser binding. Server data stays until expiry.

## Consequences
- **+** No personal data and no account. Leaked DB rows don't reveal codes (peppered HMAC) or tokens.
- **−** Anyone holding a code can open that report for up to 7 days. Mitigations: rate limit, the look-alike-free 31^6 space, no personal data in the report, and "New student" on shared phones.

## Alternatives
- A magic link by SMS or email: needs personal data, so rejected.
- Longer codes: safer, but harder for students to copy; 6 was approved.
