# ADR-0012: Offline answer queue with idempotent writes

Status: Accepted · 18 Dec 2026

## Context
FR-02 and AC-05: no answer lost on network loss, the quiz works offline, and queued answers sync in order and only once.

## Decision
- The client keeps an IndexedDB queue per session. Every answer gets a monotonically increasing `client_seq` (an integer per session, starting at 1, persisted locally).
- `POST /api/sessions/me/answers` and `POST /api/sessions/me/quiz` are **idempotent on `(session_id, client_seq)`**, enforced by a unique constraint and a stored response. A replay returns the stored `SessionView` with `replayed=true`.
- The server rejects gaps: if `client_seq > last_seq + 1` → `409 SEQ_GAP {expected_seq}`, and the client resends from that point. This guarantees order.
- The quiz items (`GET /api/quiz`) are cacheable (`ETag` = quiz version), so the client can render the whole quiz offline and post the answers in one batch.
- Typed conversation answers need the server (AI and controller). Offline, the client shows "You're offline. Tap an option, or wait to type." Taps are queued.

## Consequences
- **+** Exactly-once, in-order persistence across flaky networks.
- **−** The client must handle `SEQ_GAP` and `STATE_CONFLICT` (for example a queued tap for a slot that was already filled by a multi-slot answer → the server ignores it and returns the current step).

## Alternatives
- Background Sync API only: not reliable on all Android browsers; the explicit queue is portable.
