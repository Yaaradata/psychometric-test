-- 0009 success-measure views v_metric_* (YAA-92, ADR-0007, architecture §7, tech spec §10.3, MS-1..MS-5).
--
-- Rules for every view in this file:
--   * Aggregates only. No column holds a session id, trace_ref, resume code or student free text.
--     The one deliberate exception is the two review-log views (v_metric_unmatched_ideas,
--     v_metric_missing_degrees): they count the already-masked, session-free log text.
--   * The views run with the owner's rights (no security_invoker), so app_admin can read them
--     without any grant on session, session_event, rating, report or the ai_call text columns.
--   * Only app_admin may SELECT them (see the end of the file). app_student gets nothing.
--
-- How "C1 answered", "report shown" and "distress stop" are read from session_event
-- (the backend must write these events; see docs in the task document `metrics`):
--   C1 answered   = the first state_change event with from_state = 'STAGE' (the stage question is C1)
--   report shown  = the first state_change event with to_state   = 'REPORT'
--   distress stop = a session with a distress_pause event that never reached 'REPORT'

-- ---------------------------------------------------------------------------
-- Determinism replay store. The nightly replay job (BE8 builder / BE14 metrics) writes one row
-- per replayed stored result. Defined here so the view has something to read; BE8/BE14 may add
-- columns, and add the INSERT grant for whichever role runs the job (nothing is granted here).
-- ---------------------------------------------------------------------------
CREATE TABLE determinism_replay (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pathway_result_id   uuid NOT NULL REFERENCES pathway_result(id) ON DELETE CASCADE,
    replayed_at         timestamptz NOT NULL DEFAULT now(),
    replay_output_hash  text NOT NULL CHECK (replay_output_hash ~ '^[0-9a-f]{64}$')
);
CREATE INDEX determinism_replay_at_idx ON determinism_replay (replayed_at);

-- ---------------------------------------------------------------------------
-- MS-1 Finish rate (target >= 80%).
-- finish_rate_of_all      = finished / all sessions that answered C1
-- finish_rate_excl_distress = tech spec §10.3: distress stops left out of the denominator
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_completion AS
WITH c1 AS (
    SELECT session_id FROM session_event
     WHERE kind = 'state_change' AND from_state = 'STAGE' GROUP BY session_id),
rep AS (
    SELECT session_id FROM session_event
     WHERE kind = 'state_change' AND to_state = 'REPORT' GROUP BY session_id),
dist AS (
    SELECT session_id FROM session_event WHERE kind = 'distress_pause' GROUP BY session_id),
cohort AS (
    SELECT (rep.session_id IS NOT NULL)                              AS finished,
           (dist.session_id IS NOT NULL AND rep.session_id IS NULL)  AS distress_stopped
      FROM c1
      LEFT JOIN rep  ON rep.session_id  = c1.session_id
      LEFT JOIN dist ON dist.session_id = c1.session_id),
agg AS (
    SELECT count(*)                                                    AS c1_answered,
           count(*) FILTER (WHERE finished)                            AS finished,
           count(*) FILTER (WHERE distress_stopped)                    AS distress_stopped,
           count(*) FILTER (WHERE NOT finished AND NOT distress_stopped) AS dropped_other
      FROM cohort)
SELECT c1_answered                      AS sessions_c1_answered,
       finished                         AS sessions_finished,
       distress_stopped                 AS sessions_distress_stopped,
       dropped_other                    AS sessions_dropped_other,
       round(finished::numeric / NULLIF(c1_answered, 0), 4)                      AS finish_rate_of_all,
       round(finished::numeric / NULLIF(c1_answered - distress_stopped, 0), 4)   AS finish_rate_excl_distress,
       (finished::numeric / NULLIF(c1_answered, 0) >= 0.80)                      AS target_met_of_all,
       0.80::numeric                                                             AS target
  FROM agg;

-- ---------------------------------------------------------------------------
-- MS-2 Time taken (target: p80 <= 15 min). From the C1 answer to the report shown, counting
-- only gaps between consecutive events of 10 minutes or less. Median, p80 (spec) and p90 (task).
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_time_taken AS
WITH c1 AS (
    SELECT session_id, min(at) AS c1_at FROM session_event
     WHERE kind = 'state_change' AND from_state = 'STAGE' GROUP BY session_id),
rep AS (
    SELECT session_id, min(at) AS report_at FROM session_event
     WHERE kind = 'state_change' AND to_state = 'REPORT' GROUP BY session_id),
span AS (
    SELECT c1.session_id, c1.c1_at, rep.report_at
      FROM c1 JOIN rep USING (session_id) WHERE rep.report_at >= c1.c1_at),
ev AS (
    SELECT sp.session_id, e.at,
           lag(e.at) OVER (PARTITION BY sp.session_id ORDER BY e.at, e.id) AS prev_at
      FROM span sp
      JOIN session_event e ON e.session_id = sp.session_id AND e.at BETWEEN sp.c1_at AND sp.report_at),
per_session AS (
    SELECT session_id,
           COALESCE(sum(extract(epoch FROM (at - prev_at)))
                    FILTER (WHERE prev_at IS NOT NULL AND at - prev_at <= interval '10 minutes'), 0) AS active_seconds
      FROM ev GROUP BY session_id)
SELECT count(*)                                                                         AS sessions_timed,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY active_seconds) / 60)::numeric, 2) AS median_minutes,
       round((percentile_cont(0.8) WITHIN GROUP (ORDER BY active_seconds) / 60)::numeric, 2) AS p80_minutes,
       round((percentile_cont(0.9) WITHIN GROUP (ORDER BY active_seconds) / 60)::numeric, 2) AS p90_minutes,
       (percentile_cont(0.8) WITHIN GROUP (ORDER BY active_seconds) / 60 <= 15)         AS p80_target_met,
       15::numeric                                                                      AS p80_target_minutes
  FROM per_session;

-- ---------------------------------------------------------------------------
-- MS-4 AI pass rate (target >= 98%). A "call" is the first attempt of a gateway call (attempt = 1)
-- that was actually sent (not skipped for budget, breaker or kill switch). It passes if it came
-- back status 'ok' and no fallback was used.
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_ai_pass_rate AS
SELECT count(*) FILTER (WHERE attempt = 1 AND status NOT LIKE 'skipped\_%')                          AS calls,
       count(*) FILTER (WHERE attempt = 1 AND status = 'ok')                                          AS passed_first_try,
       count(*) FILTER (WHERE attempt = 1 AND status = 'ok' AND fallback = 'none')                    AS passed_no_fallback,
       count(*) FILTER (WHERE attempt = 2)                                                            AS retries,
       count(*) FILTER (WHERE status LIKE 'skipped\_%')                                               AS skipped,
       round(count(*) FILTER (WHERE attempt = 1 AND status = 'ok')::numeric
             / NULLIF(count(*) FILTER (WHERE attempt = 1 AND status NOT LIKE 'skipped\_%'), 0), 4)    AS first_try_rate,
       round(count(*) FILTER (WHERE attempt = 1 AND status = 'ok' AND fallback = 'none')::numeric
             / NULLIF(count(*) FILTER (WHERE attempt = 1 AND status NOT LIKE 'skipped\_%'), 0), 4)    AS pass_rate,
       (count(*) FILTER (WHERE attempt = 1 AND status = 'ok' AND fallback = 'none')::numeric
             / NULLIF(count(*) FILTER (WHERE attempt = 1 AND status NOT LIKE 'skipped\_%'), 0) >= 0.98) AS target_met,
       0.98::numeric                                                                                  AS target
  FROM ai_call;

-- ---------------------------------------------------------------------------
-- Determinism replay (target 100%): the stored output_hash against the hash the nightly replay
-- produced. Empty table = no replay yet: replays = 0 and the rates are NULL.
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_determinism AS
SELECT count(*)                                                       AS replays,
       count(*) FILTER (WHERE d.replay_output_hash = p.output_hash)   AS identical,
       count(*) FILTER (WHERE d.replay_output_hash <> p.output_hash)  AS mismatches,
       round(count(*) FILTER (WHERE d.replay_output_hash = p.output_hash)::numeric
             / NULLIF(count(*), 0), 4)                                AS identical_rate,
       (count(*) > 0 AND count(*) FILTER (WHERE d.replay_output_hash <> p.output_hash) = 0) AS target_met,
       max(d.replayed_at)                                             AS last_replay_at
  FROM determinism_replay d
  JOIN pathway_result p ON p.id = d.pathway_result_id;

-- ---------------------------------------------------------------------------
-- Fallback mix. One row per (category, reason). Counts events or rows, never sessions' identities.
--   mode_switch     tap-only switches by reason (cap, breaker, ai_disabled, ai_failures, off_topic)
--   fallback_event  session_event 'fallback' rows by reason
--   ai_call         failed AI attempts that ended in a fallback, by fallback kind
--   template_report reports built from the template
--   cap_hit         sessions that hit the 20 + 1 cap
--   distress_pause  distress pauses by reason
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_fallback_mix AS
SELECT 'mode_switch'::text AS category, COALESCE(reason, 'unspecified') AS reason, count(*) AS n
  FROM session_event WHERE kind = 'mode_switch' GROUP BY 2
UNION ALL
SELECT 'fallback_event', COALESCE(reason, 'unspecified'), count(*)
  FROM session_event WHERE kind = 'fallback' GROUP BY 2
UNION ALL
SELECT 'ai_call', fallback, count(*)
  FROM ai_call WHERE fallback <> 'none' GROUP BY 2
UNION ALL
SELECT 'template_report', 'template', count(*) FROM report WHERE source = 'template'
UNION ALL
SELECT 'cap_hit', 'cap', count(*) FROM session WHERE mode_reason = 'cap'
UNION ALL
SELECT 'distress_pause', COALESCE(reason, 'unspecified'), count(*)
  FROM session_event WHERE kind = 'distress_pause' GROUP BY 2;

-- Share of sessions (that answered C1) with no fallback or tap-only switch at all.
CREATE VIEW v_metric_fallback_sessions AS
WITH c1 AS (
    SELECT session_id FROM session_event
     WHERE kind = 'state_change' AND from_state = 'STAGE' GROUP BY session_id),
fb AS (
    SELECT session_id FROM session_event WHERE kind IN ('fallback', 'mode_switch') GROUP BY session_id)
SELECT count(*)                                         AS sessions_c1_answered,
       count(fb.session_id)                             AS sessions_with_fallback,
       count(*) - count(fb.session_id)                  AS sessions_without_fallback,
       round((count(*) - count(fb.session_id))::numeric / NULLIF(count(*), 0), 4) AS share_without_fallback
  FROM c1 LEFT JOIN fb ON fb.session_id = c1.session_id;

-- ---------------------------------------------------------------------------
-- AI calls per student against the cap of 20 conversation calls + 1 report call.
-- Retries of word/understand count towards the 20; the report counts once (its retry is part
-- of that 1). Skipped calls (budget, breaker, kill switch) never reached the provider: not counted.
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_ai_calls_per_student AS
WITH per_session AS (
    SELECT count(*) FILTER (WHERE job IN ('word', 'understand'))  AS conversation_calls,
           count(*) FILTER (WHERE job = 'report' AND attempt = 1) AS report_calls
      FROM ai_call
     WHERE session_id IS NOT NULL AND status NOT LIKE 'skipped\_%'
     GROUP BY session_id)
SELECT least(conversation_calls + report_calls, 22)  AS calls_bucket,    -- 22 means "22 or more"
       count(*)                                      AS students
  FROM per_session
 GROUP BY 1;

CREATE VIEW v_metric_ai_cap AS
WITH per_session AS (
    SELECT count(*) FILTER (WHERE job IN ('word', 'understand'))  AS conversation_calls,
           count(*) FILTER (WHERE job = 'report' AND attempt = 1) AS report_calls
      FROM ai_call
     WHERE session_id IS NOT NULL AND status NOT LIKE 'skipped\_%'
     GROUP BY session_id)
SELECT count(*)                                                                   AS students_with_calls,
       count(*) FILTER (WHERE conversation_calls > 20 OR report_calls > 1)        AS students_over_cap,
       count(*) FILTER (WHERE conversation_calls + report_calls = 21)             AS students_at_cap,
       COALESCE(max(conversation_calls + report_calls), 0)                        AS max_calls,
       round(avg(conversation_calls + report_calls), 2)                           AS mean_calls
  FROM per_session;

-- ---------------------------------------------------------------------------
-- Calls and tokens per hour (every gateway attempt), with the hourly breaker.
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_ai_hourly AS
WITH calls AS (
    SELECT date_trunc('hour', created_at)                              AS hour_start,
           count(*) FILTER (WHERE status NOT LIKE 'skipped\_%')         AS calls,
           count(*) FILTER (WHERE status = 'skipped_breaker')           AS skipped_by_breaker,
           COALESCE(sum(tokens_in), 0)                                  AS tokens_in,
           COALESCE(sum(tokens_out), 0)                                 AS tokens_out,
           COALESCE(sum(cost_usd), 0)                                   AS cost_usd
      FROM ai_call GROUP BY 1),
brk AS (
    SELECT date_trunc('hour', window_start) AS hour_start, count(*) AS breaker_opened
      FROM security_event WHERE kind = 'ai_breaker_open' GROUP BY 1)
SELECT COALESCE(c.hour_start, b.hour_start)  AS hour_start,
       COALESCE(c.calls, 0)                  AS calls,
       COALESCE(c.skipped_by_breaker, 0)     AS skipped_by_breaker,
       COALESCE(c.tokens_in, 0)              AS tokens_in,
       COALESCE(c.tokens_out, 0)             AS tokens_out,
       COALESCE(c.cost_usd, 0)               AS cost_usd,
       COALESCE(b.breaker_opened, 0)         AS breaker_opened
  FROM calls c FULL OUTER JOIN brk b ON b.hour_start = c.hour_start;

-- Breaker state now: open if an ai_breaker_open event exists for the current hour window.
CREATE VIEW v_metric_ai_breaker AS
SELECT EXISTS (SELECT 1 FROM security_event
                WHERE kind = 'ai_breaker_open' AND window_start >= date_trunc('hour', now())) AS open_now,
       (SELECT max(at) FROM security_event WHERE kind = 'ai_breaker_open')                   AS last_opened_at,
       (SELECT count(*) FROM security_event WHERE kind = 'ai_breaker_open')                  AS times_opened;

-- ---------------------------------------------------------------------------
-- MS-3 / ratings. "Sounds like you" (1-5, target mean >= 4.0) and clarity before vs after
-- (target: rise > 0 and at least 50% of students rose), over sessions that have both ratings.
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_ratings AS
WITH slu AS (
    SELECT value FROM rating WHERE kind = 'sounds_like_you'),
pairs AS (
    SELECT b.value AS before_value, a.value AS after_value
      FROM rating b JOIN rating a ON a.session_id = b.session_id AND a.kind = 'clarity_after'
     WHERE b.kind = 'clarity_before'),
s AS (
    SELECT count(*)                          AS n,
           round(avg(value), 2)              AS mean,
           count(*) FILTER (WHERE value = 1) AS r1,
           count(*) FILTER (WHERE value = 2) AS r2,
           count(*) FILTER (WHERE value = 3) AS r3,
           count(*) FILTER (WHERE value = 4) AS r4,
           count(*) FILTER (WHERE value = 5) AS r5
      FROM slu),
c AS (
    SELECT count(*)                                                AS n,
           round(avg(before_value), 2)                             AS before_mean,
           round(avg(after_value), 2)                              AS after_mean,
           round(avg(after_value - before_value), 2)               AS rise_mean,
           round(count(*) FILTER (WHERE after_value > before_value)::numeric / NULLIF(count(*), 0), 4) AS rose_share
      FROM pairs)
SELECT s.n AS sounds_like_you_n, s.mean AS sounds_like_you_mean,
       (s.mean >= 4.0) AS sounds_like_you_target_met,
       s.r1 AS sounds_like_you_1, s.r2 AS sounds_like_you_2, s.r3 AS sounds_like_you_3,
       s.r4 AS sounds_like_you_4, s.r5 AS sounds_like_you_5,
       c.n AS clarity_pairs_n, c.before_mean AS clarity_before_mean, c.after_mean AS clarity_after_mean,
       c.rise_mean AS clarity_rise_mean, c.rose_share AS clarity_rose_share,
       (c.rise_mean > 0 AND c.rose_share >= 0.5) AS clarity_target_met
  FROM s CROSS JOIN c;

-- ---------------------------------------------------------------------------
-- Review logs: counts by normalised (already masked) text. No session link exists in the source.
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_unmatched_ideas AS
SELECT lower(btrim(regexp_replace(idea_text_masked, '\s+', ' ', 'g'))) AS idea_normalised,
       count(*)                                                          AS times_logged,
       min(created_at)::date                                             AS first_seen,
       max(created_at)::date                                             AS last_seen
  FROM unmatched_idea_log GROUP BY 1;

CREATE VIEW v_metric_missing_degrees AS
SELECT lower(btrim(regexp_replace(degree_text_masked, '\s+', ' ', 'g'))) AS degree_normalised,
       count(*)                                                            AS times_logged,
       min(created_at)::date                                               AS first_seen,
       max(created_at)::date                                               AS last_seen
  FROM missing_degree_log GROUP BY 1;

-- ---------------------------------------------------------------------------
-- Security events: counts only, by kind and day (the source has no IPs and no session ids).
-- ---------------------------------------------------------------------------
CREATE VIEW v_metric_security_events AS
SELECT kind, at::date AS day, count(*) AS events, COALESCE(sum(count), 0) AS total_count
  FROM security_event GROUP BY kind, at::date;

-- ---------------------------------------------------------------------------
-- Grants: only app_admin (the metrics reader) may SELECT. app_student gets nothing.
-- ---------------------------------------------------------------------------
DO $$
DECLARE v text;
BEGIN
  FOR v IN SELECT viewname FROM pg_views WHERE schemaname = 'public' AND viewname LIKE 'v\_metric\_%' LOOP
    EXECUTE format('REVOKE ALL ON public.%I FROM PUBLIC, app_student, app_admin', v);
    EXECUTE format('GRANT SELECT ON public.%I TO app_admin', v);
  END LOOP;
END
$$;
