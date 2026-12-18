# ADR-0005: AI failure policy, budget and fallbacks

Status: Accepted · 18 Dec 2026

## Context
The approved Q&A sets: 8 s timeout for conversation calls, 30 s for the report, retry once (after 3 s, FB-1), then fall back (tap-only for the conversation, the template report). The budget is 20 conversation calls + 1 report call per student, with the report call reserved separately. A student must always be able to finish with OpenRouter fully down (AC-63).

## Decision
1. **Budget accounting in the gateway**, persisted on `session` (`ai_calls_used`, `report_call_used`) and checked inside the same DB transaction that reserves the call (`UPDATE … SET ai_calls_used = ai_calls_used + 1 WHERE id = $1 AND ai_calls_used < 20 RETURNING …`). Each HTTP attempt counts, including retries. The report slot is a separate boolean; its single retry is included in that slot.
2. **Timeouts:** a per-attempt deadline of 8 s (`AI_TIMEOUT_CONVERSATION_S`) or 30 s (`AI_TIMEOUT_REPORT_S`), enforced by httpx timeouts plus an asyncio deadline. **Retry once after 3 s** on timeout, 5xx, 429, network error, invalid JSON or schema failure. No retry on 4xx auth or config errors (alert-level log instead). The report retry is skipped if it can't finish within the 35 s user-facing bound.
3. **Fallbacks:**
   - Any conversation call (`word` or `understand`) that fails on both attempts (spec §4.2 "an AI call fails twice") → the **session mode switches to `tap_only`** for the rest of the conversation (no switch back, FB-2). The failed `word` shows standard wording; the failed `understand` treats the answer as `unclear`.
   - Cap reached (20) → `tap_only`. The 6:00 clock → `tap_only`.
   - `report` failure or invalid output → the template report from the same container; `report.source = template`.
4. **Budget-saving policy:** an `understand` call is preferred over a `word` call. A word call is made only when `calls_remaining > remaining_applicable_slots + 1`; otherwise standard wording is used. Tap answers never call AI.
5. **Tap-only mode** is a first-class UI state: the API returns `allow_text=false` and the client hides the text box.

## Consequences
- **+** Every failure path ends in a working, testable state. The budget is atomic under concurrent requests.
- **−** The worst-case conversation turn is 8 + 3 + 8 = 19 s before the fallback. The UI shows a typing indicator, and after 10 s a "still thinking…" line.

## Alternatives
- Circuit breaker across sessions: useful later; for now per-session degradation is enough and simpler to test.
- No retry: lower latency, but a worse pass rate; the approved Q&A requires one retry.
