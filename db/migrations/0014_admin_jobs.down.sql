REVOKE ALL ON FUNCTION determinism_replay_inputs(integer) FROM app_admin;
DROP FUNCTION determinism_replay_inputs(integer);
REVOKE INSERT ON determinism_replay FROM app_admin;
DROP INDEX ai_call_text_unpurged_idx;
ALTER TABLE ai_call DROP COLUMN text_purged_at;
