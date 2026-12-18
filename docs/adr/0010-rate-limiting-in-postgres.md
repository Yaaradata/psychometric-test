# ADR-0010: Rate limiting and admin auth on PostgreSQL

Status: Accepted · 18 Dec 2026

## Context
The approved Q&A requires rate limits on resume codes and admin login, and hashed admin passwords. The system is one laptop with one PostgreSQL. Adding Redis just for counters adds a service to run.

## Decision
- A `rate_limit(key_hash, bucket, window_start, count, locked_until)` table, updated with `INSERT … ON CONFLICT DO UPDATE` in one statement. Rows are purged after 1 day (purge job, architecture §7).
- **Domain-separated keys (threat model §5.9, C13):** `key_hash = HMAC-SHA256(RATE_LIMIT_KEY, "rl-ip:" + ip)` for per-IP buckets and `HMAC-SHA256(RATE_LIMIT_KEY, "rl-user-ip:" + username + "|" + ip)` for admin logins. `RATE_LIMIT_KEY` is a dedicated secret, never `RESUME_CODE_PEPPER`, so no HMAC output is reused across purposes. No raw IPs are stored.
  - Resume code: 5 wrong codes per IP per 15 min → `locked_until = now + 15 min` → `429 RESUME_LOCKED` with `Retry-After`. Correct codes don't count.
  - **Global wrong-code counter (S1, C13):** every wrong code also increments the bucket `resume_wrong_global` (key `"rl-global"`). Above `RESUME_GLOBAL_ALERT_THRESHOLD` (default 200) in 15 min, one `security_event` row (`kind = resume_bruteforce_suspected`, count, window; no IPs) is written per window and shown on the admin dashboard. It alerts; it does not lock everyone out.
  - Admin login: 5 failures per (username, IP) per 15 min → 15-min lockout; the response doesn't reveal whether the user exists. Every failed login is audit-logged.
  - Session creation: 30 per IP per hour (protects the no-spend-cap AI budget; threat model D5).
  - AI global breaker: bucket `ai_global`, 1-hour window, limit `AI_GLOBAL_HOURLY_CALL_LIMIT` (ADR-0002).
- **Client IP and the proxy (threat model D2, C8):** the api takes the client IP from the socket, or, only when the socket peer is `TRUSTED_PROXY` (the compose `web` container), from exactly **one** hop of `X-Forwarded-For`. The `web` proxy **overwrites** (never appends to) `X-Forwarded-For` with the real client address it saw, so client-supplied values are discarded. QA: a spoofed `X-Forwarded-For` neither resets nor moves a counter, and two clients don't share a lockout.
- **Origin check (threat model T3, T4, C8):** every non-GET request (student and admin) must carry an `Origin` header equal to `PUBLIC_ORIGIN`; otherwise `403 ORIGIN_REJECTED`. Student writes also require `Content-Type: application/json`. This is in addition to `SameSite` cookies and the admin CSRF token.
- **Admin network restriction (threat model S6, C7):** admin routes (`/api/admin/*` and the admin UI pages) answer `404` unless the client IP (as resolved above) is inside `ADMIN_ALLOWED_CIDRS` (default `127.0.0.1/32,::1/128`). Widening it for a demo is an explicit config change. **TOTP** for every admin account is a pilot gate (P6, SEC-53), not in this build.
- **Admin passwords:** argon2id (`argon2-cffi` defaults ≥ m=64 MiB, t=3, p=4), at least 12 characters and not on a bundled common-password list, rehashed on login if the parameters change. Sessions are server-side (`admin_session` table, random token in an `HttpOnly; Secure; SameSite=Strict` cookie, signed with `ADMIN_SESSION_SECRET`), with a 30-min idle and 12-h absolute timeout and a CSRF double-submit token. Role changes require the acting admin to re-enter their password.

## Consequences
- **+** No extra service; the counters are durable across restarts.
- **+** Admin login is unreachable from the LAN by default; many-IP code guessing becomes visible.
- **−** A DB write per attempt. This is negligible at this scale. For the cloud phase, revisit with the WAF or gateway rate limits.
- **−** One more secret (`RATE_LIMIT_KEY`); rotating it only resets the counters.

Amended 18 Dec 2026 (YAA-34): domain-separated keys and global wrong-code counter (C13), XFF overwrite and Origin check (C8), `ADMIN_ALLOWED_CIDRS` and TOTP note (C7).

## Alternatives
- In-memory counters: lost on restart and wrong with 2 workers.
- Redis: fine later; unnecessary now.
