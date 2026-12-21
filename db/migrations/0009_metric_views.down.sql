-- 0009 down: drop the v_metric_* views and the determinism_replay table (replay rows are lost).

DROP VIEW IF EXISTS v_metric_security_events, v_metric_missing_degrees, v_metric_unmatched_ideas,
                    v_metric_ratings, v_metric_ai_breaker, v_metric_ai_hourly, v_metric_ai_cap,
                    v_metric_ai_calls_per_student, v_metric_fallback_sessions, v_metric_fallback_mix,
                    v_metric_determinism, v_metric_ai_pass_rate, v_metric_time_taken, v_metric_completion;
DROP TABLE IF EXISTS determinism_replay;
