# ADR-0010: Rate limiting and admin auth on PostgreSQL

Status: Accepted · 18 Dec 2026

## Context
The approved Q&A requires rate limits on resume codes and admin login, and hashed admin passwords. The system is one laptop with one PostgreSQL. Adding Redis just for counters adds a service to run.

## Decision
- A `rate_limit(key_hash, bucket, window_start, count, locked_until)` table, updated with `INSERT … ON CONFLICT DO UPDATE` in one statement. Keys are `HMAC(RESUME_CODE_PEPPER, ip)` (no raw IPs stored), rows are purged after 1 day.
  - Resume code: 5 wrong codes per IP per 15 min → `locked_until = now + 15 min` → `429 RESUME_LOCKED` with `Retry-After`. Correct codes don't count.
  - Admin login: 5 failures per (username, IP) per 15 min → 15-min lockout; the response doesn't reveal whether the user exists.
  - Session creation: 30 per IP per hour (protects the no-spend-cap AI budget; threat model).
- Client IP is taken from the socket, or from `X-Forwarded-For` only when `TRUSTED_PROXY` is set (the compose `web` proxy).
- **Admin passwords:** argon2id (`argon2-cffi` defaults ≥ m=64 MiB, t=3, p=4), at least 12 characters, rehashed on login if the parameters change. Sessions are server-side (`admin_session` table, random token in an `HttpOnly; Secure; SameSite=Strict` cookie, signed with `ADMIN_SESSION_SECRET`), with a 30-min idle and 12-h absolute timeout and a CSRF double-submit token.

## Consequences
- **+** No extra service; the counters are durable across restarts.
- **−** A DB write per attempt. This is negligible at this scale. For the cloud phase, revisit with the WAF or gateway rate limits.

## Alternatives
- In-memory counters: lost on restart and wrong with 2 workers.
- Redis: fine later; unnecessary now.
