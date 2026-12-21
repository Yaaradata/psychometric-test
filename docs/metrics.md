# Success-measure views (`v_metric_*`)

Observability Engineer · YAA-92 · migration `db/migrations/0009_metric_views.up.sql` · tests `db/tests/test_metric_views.py` · saved debug queries `db/queries/metrics.sql`

Source of truth: ADR-0007, architecture §7, tech spec §10.3 (MS-1…MS-5). `GET /api/admin/metrics` (BE14, YAA-85) reads these views; this task does not touch the endpoint.

## Rules for every view
- **Aggregates only.** No session id, `trace_ref`, resume code, token or student text. A test checks every column of every view. The only text columns are fixed vocabularies (`category`, `reason`, `kind`) and the two review-log views below.
- **Owner rights.** The views run as their owner, so `app_admin` reads them with no grant on `session`, `session_event`, `rating`, `report` or the `ai_call` text columns.
- **Grants.** `SELECT` for `app_admin` only (the metrics reader), the pattern of 0006. `app_student` and `PUBLIC` get nothing; a test checks both roles and the exact grant list.
- **No `now()` in the measures**, except `v_metric_ai_breaker.open_now`. Filter by date in the API if a window is needed.

## What the views read from `session_event`
The backend must write these events (they are the contract between this task and BE/AI tasks):

| Reading | Event |
|---|---|
| **C1 answered** (the stage question) | first `state_change` with `from_state = 'STAGE'` |
| **Report shown** | first `state_change` with `to_state = 'REPORT'` |
| **Distress stop** | a `distress_pause` event on a session that never reached `REPORT` |
| Tap-only switch | `mode_switch`, `reason` = cap, breaker, ai_disabled, ai_failures or off_topic |

A session with no C1 event is in no cohort, whatever else it has.

## Views

| View | Measure | Definition | Target |
|---|---|---|---|
| `v_metric_completion` | MS-1 Finish rate | `sessions_finished` ÷ `sessions_c1_answered` = `finish_rate_of_all`. Distress stops are counted separately (`sessions_distress_stopped`) and `finish_rate_excl_distress` leaves them out of the denominator, as tech spec §10.3 says. `sessions_dropped_other` = answered C1, no report, no distress stop. A session that paused for distress and still finished counts as finished. | ≥ 80% (`target_met_of_all`) |
| `v_metric_time_taken` | MS-2 Time taken | Per finished session: C1 time to report time, adding only gaps of ≤ 10 minutes between consecutive events. `median_minutes`, `p80_minutes` (spec target) and `p90_minutes` (requested here). | p80 ≤ 15 min |
| `v_metric_ai_pass_rate` | AI pass rate | A *call* is an `ai_call` row with `attempt = 1` that was sent (not `skipped_*`). `pass_rate` = calls with `status = 'ok'` and `fallback = 'none'` ÷ calls. `first_try_rate` ignores fallback. Also `retries` (attempt 2) and `skipped`. | ≥ 98% |
| `v_metric_determinism` | Determinism replay | Rows of `determinism_replay` whose `replay_output_hash` equals `pathway_result.output_hash`. `identical_rate`; `target_met` is false until at least one replay exists. | 100% |
| `v_metric_fallback_mix` | Fallback mix | Rows `(category, reason, n)`: `mode_switch` by reason, `fallback_event` by reason, `ai_call` by fallback kind, `template_report`, `cap_hit`, `distress_pause` by reason. | tracked |
| `v_metric_fallback_sessions` | Sessions with no fallback | Among sessions that answered C1: how many had a `fallback` or `mode_switch` event, and `share_without_fallback`. | tracked |
| `v_metric_ai_calls_per_student` | Calls per student | Histogram: `calls_bucket` (22 = "22 or more") and `students`. Counts word/understand attempts (retries count toward the 20) plus the report call once; skipped calls are not counted. | cap 20 + 1 |
| `v_metric_ai_cap` | Calls vs the cap | `students_over_cap` (more than 20 conversation calls or more than 1 report call), `students_at_cap` (total 21), `max_calls`, `mean_calls`. | 0 over cap |
| `v_metric_ai_hourly` | Calls and tokens per hour | Per hour: `calls` (sent attempts), `skipped_by_breaker`, `tokens_in`, `tokens_out`, `cost_usd`, `breaker_opened` (`ai_breaker_open` security events in that hour window). | tracked |
| `v_metric_ai_breaker` | Breaker state | `open_now` (an `ai_breaker_open` event exists for the current hour), `last_opened_at`, `times_opened`. | tracked |
| `v_metric_ratings` | Ratings | "Sounds like you": `n`, mean, counts for 1–5. Clarity: for sessions with both `clarity_before` and `clarity_after`: mean before, mean after, `clarity_rise_mean`, `clarity_rose_share`. | sounds-like-you ≥ 4.0; rise > 0 and ≥ 50% rose |
| `v_metric_unmatched_ideas` | Review log (FR-52) | Count by normalised text (lower case, trimmed, spaces collapsed), `first_seen`, `last_seen`. The source rows are already masked and have no session link. | review |
| `v_metric_missing_degrees` | Review log (KB-9) | Same, for `missing_degree_log`. | review |
| `v_metric_security_events` | Security events | Per `kind` and day: `events` (rows) and `total_count` (sum of the stored counts). No IPs or session ids exist in the source. | tracked |

Not covered by a view: MS-3 sample review (50 reports rated by the team; manual).

## Decisions to confirm in review
1. **Finish rate has two numbers.** The task asks for finished ÷ all C1-answered; the tech spec excludes distress stops from the denominator. Both are returned; the API/dashboard can show either. `target_met_of_all` uses the stricter one.
2. **p90 added next to the spec's p80.**
3. **`determinism_replay` is new.** No replay table existed. 0009 creates a minimal one (`pathway_result_id`, `replayed_at`, `replay_output_hash`) so the view has a source. BE8/BE14 can add columns; whichever role runs the nightly job needs an INSERT grant (none is given here, so nothing can write to it yet except the owner).
4. **Event contract above** (`STAGE → …` for C1, `→ REPORT` for report shown). If the backend names the transitions differently, change the three CTEs at the top of 0009 together.
5. **Breaker state** is read from `security_event` (`ai_breaker_open`), because the limit itself is an env setting and not stored in the database.

## Saved queries
`db/queries/metrics.sql` (11 queries for psql): calls by job/status, by slot, latency percentiles, slowest calls, validation failures, other failures, fallbacks, skipped calls, pass rate per prompt version, cost by model, hourly view. They read metadata only, never `input_masked` or `output`.
