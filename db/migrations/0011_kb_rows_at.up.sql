-- 0011 kb_rows_at(table, N): the KB as it was at snapshot N, for the KB read service (YAA-60).
--
-- Why: the student pool reads only kb_live_* (approved rows, right now). Builder replay
-- (ADR-0004) needs snapshot N, which includes rows that are `superseded` today. The student
-- role must not read base tables (C1, AC-65), so this SECURITY DEFINER function is the one
-- door: it returns only rows that were live at N (approved, or superseded after N), never
-- drafts or rejected rows, for releases up to the connection's app.release, without the
-- governance and authorship columns (same column rule as kb_live_*).
--
-- Snapshot range per row is half-open [kb_version_from, kb_version_to) (data-model.md).

CREATE FUNCTION kb_rows_at(p_table text, p_version bigint) RETURNS SETOF jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM public.kb_tables k WHERE k.table_name = p_table) THEN
    RAISE EXCEPTION 'unknown KB table' USING ERRCODE = '22023';
  END IF;
  IF p_version IS NULL OR p_version < 0 OR p_version > public.kb_current_snapshot() THEN
    RAISE EXCEPTION 'snapshot % does not exist', p_version USING ERRCODE = '22023';
  END IF;
  RETURN QUERY EXECUTE format(
    'SELECT to_jsonb(t.*) - %L::text[]
       FROM public.%I t
      WHERE t.status IN (''approved'', ''superseded'')
        AND t.kb_version_from <= $1
        AND (t.kb_version_to IS NULL OR t.kb_version_to > $1)
        AND t.release <= public.kb_app_release()
      ORDER BY t.id',
    ARRAY['status','ai_drafted','source_url_opened','checked_by','checked_on','content_sha',
          'rejected_reason','created_by','created_at','updated_by','updated_at','editors',
          'approved_by','approved_at','superseded_at','kb_version_to'],
    p_table)
  USING p_version;
END
$$;
REVOKE ALL ON FUNCTION kb_rows_at(text, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION kb_rows_at(text, bigint) TO app_student, app_admin;
