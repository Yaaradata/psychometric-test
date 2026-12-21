-- Saved debug queries over ai_call (ADR-0007: no trace UI, so debugging is SQL).
-- Run in psql as the owner role on a LOCAL database:   \i db/queries/metrics.sql   (or paste one query)
-- or: psql "$DATABASE_URL" -v window="'24 hours'" -f db/queries/metrics.sql
-- Each query is read-only. They show metadata only: never input_masked or output.
-- The success-measure views (v_metric_*) are in migration 0009; see the `metrics` task document.

\if :{?window} \else \set window '''24 hours''' \endif

-- Q1. Calls by job and status (last :window)
SELECT job, status, count(*) AS calls
  FROM ai_call
 WHERE created_at >= now() - :window::interval
 GROUP BY job, status
 ORDER BY job, calls DESC;

-- Q2. Calls by slot: volume, failure rate and mean latency per question
SELECT slot, job, count(*) AS calls,
       count(*) FILTER (WHERE status <> 'ok') AS not_ok,
       round(count(*) FILTER (WHERE status <> 'ok')::numeric / count(*), 3) AS not_ok_rate,
       round(avg(latency_ms)) AS mean_latency_ms
  FROM ai_call
 WHERE created_at >= now() - :window::interval AND status NOT LIKE 'skipped\_%'
 GROUP BY slot, job
 ORDER BY not_ok_rate DESC, calls DESC;

-- Q3. Latency by job: p50 / p95 / max in ms, only calls that returned (ok or invalid)
SELECT job,
       count(*) AS calls,
       percentile_cont(0.5)  WITHIN GROUP (ORDER BY latency_ms) AS p50_ms,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms,
       max(latency_ms) AS max_ms
  FROM ai_call
 WHERE created_at >= now() - :window::interval AND status IN ('ok', 'invalid') AND latency_ms IS NOT NULL
 GROUP BY job
 ORDER BY job;

-- Q4. Slowest 20 calls (target: AI turn p95 < 4 s, hard timeout 8 s; report 30 s)
SELECT id, created_at, job, slot, attempt, status, latency_ms, model_used, provider_used
  FROM ai_call
 WHERE created_at >= now() - :window::interval AND latency_ms IS NOT NULL
 ORDER BY latency_ms DESC
 LIMIT 20;

-- Q5. Validation failures: which checks reject AI output most often
SELECT job, slot, err AS validation_error, count(*) AS times
  FROM ai_call, unnest(validation_errors) AS err
 WHERE created_at >= now() - :window::interval AND status = 'invalid'
 GROUP BY job, slot, err
 ORDER BY times DESC
 LIMIT 50;

-- Q6. Failures other than validation: timeouts, errors, provider rejections, by error code
SELECT job, status, COALESCE(error_code, '-') AS error_code, http_status, count(*) AS times
  FROM ai_call
 WHERE created_at >= now() - :window::interval AND status IN ('timeout', 'error', 'rejected_provider')
 GROUP BY job, status, error_code, http_status
 ORDER BY times DESC;

-- Q7. Fallback used: what the student saw instead of AI, by job and fallback kind
SELECT job, fallback, count(*) AS calls
  FROM ai_call
 WHERE created_at >= now() - :window::interval AND fallback <> 'none'
 GROUP BY job, fallback
 ORDER BY calls DESC;

-- Q8. Skipped calls (budget, breaker, kill switch): never sent to the provider
SELECT date_trunc('hour', created_at) AS hour, status, count(*) AS calls
  FROM ai_call
 WHERE created_at >= now() - :window::interval AND status LIKE 'skipped\_%'
 GROUP BY 1, 2
 ORDER BY 1 DESC, 2;

-- Q9. Prompt versions: pass rate per prompt version (spot a bad prompt release)
SELECT prompt_version, job, count(*) AS calls,
       round(count(*) FILTER (WHERE status = 'ok' AND fallback = 'none')::numeric / count(*), 3) AS pass_rate
  FROM ai_call
 WHERE attempt = 1 AND status NOT LIKE 'skipped\_%' AND created_at >= now() - :window::interval
 GROUP BY prompt_version, job
 ORDER BY job, prompt_version;

-- Q10. Cost and tokens by model (last :window)
SELECT COALESCE(model_used, model_requested) AS model, count(*) AS calls,
       sum(tokens_in) AS tokens_in, sum(tokens_out) AS tokens_out, round(sum(cost_usd), 4) AS cost_usd
  FROM ai_call
 WHERE created_at >= now() - :window::interval
 GROUP BY 1
 ORDER BY calls DESC;

-- Q11. Calls and tokens per hour with the breaker (same data as v_metric_ai_hourly)
SELECT * FROM v_metric_ai_hourly ORDER BY hour_start DESC LIMIT 48;
