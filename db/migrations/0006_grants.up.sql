-- 0006 least-privilege grants for the two runtime pools (C1, ADR-0008, architecture §6-§7,
-- CTO grant notes on YAA-25). Every grant is explicit; nothing is granted ON ALL TABLES.

-- Start from zero in case of re-runs.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_student, app_admin;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM app_student, app_admin;
REVOKE ALL ON FUNCTION kb_register(text) FROM PUBLIC;

-- ===========================================================================
-- app_student: student routers, KB read service, AI gateway (DATABASE_URL_STUDENT)
-- ===========================================================================

-- KB: approved rows of the current release only, through the views. No base KB table.
DO $$
DECLARE t text;
BEGIN
  FOR t IN SELECT table_name FROM public.kb_tables LOOP
    EXECUTE format('GRANT SELECT ON public.kb_live_%s TO app_student', t);
  END LOOP;
END
$$;
GRANT SELECT ON interest_area, twelfth_group, app_config TO app_student;

-- Own session and flow tables. No DELETE anywhere: "New student" revokes by
-- setting token_hash to NULL, and data stays until expiry.
GRANT SELECT, INSERT, UPDATE ON session            TO app_student;
GRANT INSERT                 ON session_event      TO app_student;
GRANT SELECT, INSERT         ON turn               TO app_student;
GRANT SELECT, INSERT, UPDATE ON slot_state         TO app_student;
GRANT SELECT, INSERT, UPDATE ON confirmation_round TO app_student;
GRANT SELECT, INSERT, UPDATE ON profile            TO app_student;
GRANT SELECT, INSERT, UPDATE ON quiz_response      TO app_student;
GRANT SELECT, INSERT, UPDATE ON interest_score     TO app_student;
GRANT SELECT, INSERT         ON pathway_result     TO app_student;
GRANT SELECT, INSERT         ON report             TO app_student;
GRANT UPDATE (nudge)         ON report             TO app_student;
GRANT SELECT, INSERT, UPDATE ON rating             TO app_student;

-- AI gateway writes one row per attempt (it never reads other sessions' calls).
GRANT INSERT ON ai_call TO app_student;

-- Rate limits on student routes: session creation, resume-code lockout, global
-- wrong-code counter, AI breaker (ADR-0010, C13). SELECT is needed to read
-- locked_until / count and for INSERT ... ON CONFLICT DO UPDATE.
GRANT SELECT, INSERT, UPDATE ON rate_limit TO app_student;
GRANT INSERT ON security_event TO app_student;

-- Write-only logs (no session ids in any of them).
GRANT INSERT ON distress_flag, unmatched_idea_log, missing_degree_log, student_question_log TO app_student;

-- ===========================================================================
-- app_admin: admin routers, KB approval, purge job (DATABASE_URL_ADMIN)
-- ===========================================================================

-- KB authoring and approval. No DELETE: rows are superseded, never removed.
DO $$
DECLARE t text;
BEGIN
  FOR t IN SELECT table_name FROM public.kb_tables LOOP
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON public.%I TO app_admin', t);
    EXECUTE format('GRANT SELECT ON public.kb_live_%s TO app_admin', t);
  END LOOP;
END
$$;
GRANT SELECT ON kb_tables, kb_snapshot, interest_area, twelfth_group TO app_admin;

-- Users, admin sessions, config.
GRANT SELECT, INSERT, UPDATE         ON admin_user    TO app_admin;
GRANT SELECT, INSERT, UPDATE, DELETE ON admin_session TO app_admin;
GRANT SELECT, UPDATE                 ON app_config    TO app_admin;

-- Audit log: append-only (ADR-0008). No UPDATE, DELETE or TRUNCATE.
GRANT SELECT, INSERT ON audit_log TO app_admin;

-- Purge job (architecture §7, C12) and the admin views that need these tables.
-- Column list, not the whole table (security review RC3): no session_id or trace_ref, so an
-- admin can't link a distress excerpt to a session (C10/I6), and no masked text, which no
-- admin route needs. The purge job nulls the text by created_at without reading it.
GRANT SELECT (id, job, slot, attempt, model_requested, model_used, provider_used, prompt_version,
              prompt_sha, masker_version, input_sha, status, http_status, error_code,
              validation_errors, latency_ms, tokens_in, tokens_out, cost_usd, fallback, created_at)
  ON ai_call TO app_admin;                                             -- dashboard metrics
GRANT UPDATE (input_masked, output) ON ai_call TO app_admin;          -- null text after 30 days

GRANT SELECT, DELETE ON distress_flag TO app_admin;                    -- delete after 90 days
GRANT UPDATE (reviewed, reviewed_on) ON distress_flag TO app_admin;    -- markFlagReviewed

GRANT SELECT, INSERT, UPDATE, DELETE ON rate_limit TO app_admin;       -- admin-login limiter + 1-day purge
GRANT SELECT, INSERT, DELETE ON security_event TO app_admin;           -- dashboard, admin_lockout, 90-day purge

GRANT SELECT ON unmatched_idea_log, missing_degree_log, student_question_log TO app_admin;  -- exports
