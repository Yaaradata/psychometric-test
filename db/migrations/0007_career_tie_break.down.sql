-- 0007 down: remove subjects_used and tie_priority from careers and rebuild kb_live_careers
-- as 0003 left it. Values in the two columns are lost.

DROP VIEW kb_live_careers;

ALTER TABLE careers
    DROP CONSTRAINT careers_tie_priority_unique_live,
    DROP CONSTRAINT careers_tie_priority_live,
    DROP CONSTRAINT careers_tie_priority_positive,
    DROP CONSTRAINT careers_subjects_used_clean,
    DROP COLUMN tie_priority,
    DROP COLUMN subjects_used;

DO $$
DECLARE
  live_cols text;
BEGIN
  SELECT string_agg(quote_ident(a.attname), ', ' ORDER BY a.attnum)
    INTO live_cols
    FROM pg_attribute a
   WHERE a.attrelid = 'public.careers'::regclass
     AND a.attnum > 0 AND NOT a.attisdropped
     AND a.attname NOT IN ('status','ai_drafted','source_url_opened','checked_by','checked_on',
                           'content_sha','rejected_reason','created_by','created_at','updated_by',
                           'updated_at','editors','approved_by','approved_at','superseded_at','kb_version_to');
  EXECUTE format('CREATE VIEW public.kb_live_careers WITH (security_barrier = true) AS
                    SELECT %s FROM public.careers
                     WHERE status = ''approved'' AND release <= public.kb_app_release()', live_cols);
END
$$;

GRANT SELECT ON kb_live_careers TO app_student;
GRANT SELECT ON kb_live_careers TO app_admin;
