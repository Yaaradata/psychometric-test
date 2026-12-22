-- 0013 admin maintenance jobs (YAA-85, BE14): nightly purge and determinism replay.
--
-- 1. ai_call.text_purged_at: set when the purge job nulls input_masked and output (30 days).
--    app_admin may not SELECT those two text columns (0006, RC3), so it cannot ask "which rows
--    still hold text". This stamp lets the job touch each row once, and count exactly what it did.
-- 2. determinism_replay: app_admin may INSERT the replay result (the job's only write).
-- 3. determinism_replay_inputs(): the replay needs the stored profile, and app_admin has no grant
--    on `profile` or `pathway_result`. This SECURITY DEFINER function returns only what the replay
--    needs (profile, versions, stored hash) for final results not replayed yet, with NO session id,
--    so the admin pool cannot link a profile to a session or to a resume code (C1, C10).

ALTER TABLE ai_call ADD COLUMN text_purged_at timestamptz;
CREATE INDEX ai_call_text_unpurged_idx ON ai_call (created_at) WHERE text_purged_at IS NULL;
GRANT SELECT (text_purged_at), UPDATE (text_purged_at) ON ai_call TO app_admin;

GRANT INSERT ON determinism_replay TO app_admin;

CREATE FUNCTION determinism_replay_inputs(p_limit integer)
RETURNS TABLE (pathway_result_id uuid, profile jsonb, kb_version bigint,
               rules_version text, output_hash text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT p.id, pr.profile, p.kb_version, p.rules_version, p.output_hash
    FROM public.pathway_result p
    JOIN public.profile pr ON pr.session_id = p.session_id
   WHERE p.kind = 'final'
     AND NOT EXISTS (SELECT 1 FROM public.determinism_replay d WHERE d.pathway_result_id = p.id)
   ORDER BY p.created_at DESC
   LIMIT least(greatest(p_limit, 1), 500)
$$;
REVOKE ALL ON FUNCTION determinism_replay_inputs(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION determinism_replay_inputs(integer) TO app_admin;
