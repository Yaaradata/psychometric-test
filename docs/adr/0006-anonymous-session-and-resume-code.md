# ADR-0006: Anonymous session token and resume code

Status: Accepted · 18 Dec 2026

## Context
There is no login and no personal data (DP-1, A-4). Students must resume within 7 days of the last activity on the same browser, or on any browser using a 6-character code (FR-01–04). Shared phones are common (FR-05).

## Decision
- On `POST /api/sessions`: create `session.id` (UUIDv4, internal only), a **session token** (32 random bytes, base64url) and a **resume code** (6 chars from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, generated with `secrets`).
- Store `token_hash = sha256(token)` and `resume_code_hash = HMAC-SHA256(RESUME_CODE_PEPPER, code)`. Neither raw value is ever stored or logged. The code is returned once in the create response and shown on screen. The client may keep it in localStorage for the "your code" reminder; it is not a secret against the device owner.
- The token goes in the cookie `cg_session` (`HttpOnly; Secure; SameSite=Lax; Path=/api`), with `X-Session` accepted for automated tests only (refused when `APP_ENV=prod`).
- **Tokens are only ever created by the server.** An unknown, revoked or forged token is refused with `401` and never adopted (no session fixation).
- **Safe defaults (threat model S3, I13, C14):** `APP_ENV` defaults to `prod` in compose and in the settings class, so `X-Session` is opt-in for tests, not opt-out. `COOKIE_SECURE` defaults to `true`; the api **refuses to start** with `COOKIE_SECURE=false` unless `WEB_BIND_HOST` is `127.0.0.1`/`localhost` (the only published port is bound to localhost). LAN phone testing goes through the local TLS proxy, never by turning `Secure` off.
- **Expiry:** `expires_at = last_activity_at + 7 days`, sliding on every write. After expiry the token, code and report are refused (`410 SESSION_EXPIRED`). The state becomes `EXPIRED`.
- **Resume by code:** `POST /api/sessions/resume {code}` → a new token is issued (the old token is revoked by rotating `token_hash`). It is rate-limited (ADR-0010). The response always requires a "Continue" tap (FR-06). The code travels only in the POST body, never in a URL or query string, and there is no "share link with code" feature (I3).
- **Collision:** a unique index on `resume_code_hash` among non-expired sessions; regenerate on conflict.
- **Shared phones (threat model S4, I2, C4):**
  - The landing screen **never auto-opens** an existing session. When a cookie may be present it shows "Continue your test" and "New student" side by side; only a tap on "Continue your test" calls `GET /api/sessions/me`.
  - **New student:** `DELETE /api/sessions/me` **revokes the token server-side** (`token_hash` set to null, `session_event` `revoked`), so the old cookie value stops working even if copied, and clears the cookie. The session and its data stay until expiry and can still be reopened with the resume code. The client then clears the localStorage code reminder, the IndexedDB answer queue and the Cache Storage entries for the session before showing S1.
  - The IndexedDB queue deletes each entry as soon as it is acknowledged, and is cleared on `401` and `410 SESSION_EXPIRED`.
  - The report screen shows the code with a "keep this private" line.
- **Distress pause is server-side (threat model T2, C3):** while `state = PAUSED_DISTRESS`, every student write except `distress/resume` returns `409 SESSION_PAUSED` with the distress view. For a `self_harm` pause, `distress/resume {continue}` is accepted only after a **fresh** `GET /api/sessions/me` has returned the S11 "welcome back" step (the server records `resume_armed_at` on that GET and clears it on use); a `continue` in the same flow as the S10 pause screen gets `409 STATE_CONFLICT`.

## Consequences
- **+** No personal data and no account. Leaked DB rows don't reveal codes (peppered HMAC) or tokens.
- **+** On a shared phone the next person cannot open the previous student's session by tapping through, and the old cookie is dead server-side after "New student".
- **−** Anyone holding a code can open that report for up to 7 days. Mitigations: rate limit, the look-alike-free 31^6 space, no personal data in the report, and "New student" on shared phones.
- **−** Returning students on their own phone need one extra tap ("Continue your test").

Amended 18 Dec 2026 (YAA-34): server-side revoke, no auto-resume and client clean-up (C4), distress enforcement (C3), `APP_ENV`/`COOKIE_SECURE` defaults (C14).

## Alternatives
- A magic link by SMS or email: needs personal data, so rejected.
- Longer codes: safer, but harder for students to copy; 6 was approved.
