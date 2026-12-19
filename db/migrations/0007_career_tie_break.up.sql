-- 0007 careers: subjects_used and tie_priority for the career tie rule
-- (changed 19 Dec 2026, decided by Usha; YAA-41; tech spec §6.5, ADR-0004).
--
-- When rank scores tie, the pathway builder compares, in order:
--   1. alternatives only: not needing the main pathway's entrance exam;
--   2. fewer conflicts with study years / earn soon (then shorter route if earn soon = quickly);
--   3. more liked subjects used (careers.subjects_used), then fewer hard subjects tested
--      (careers.subjects_used plus the subjects tested by the career's entrance exams);
--   4. lower careers.tie_priority. Never the career id.
-- Step 4 must always decide, so tie_priority is required and unique among live careers.
--
-- How "unique among live careers of one KB version" is enforced on the versioned table:
--   * The live careers are exactly the rows with status = 'approved' (kb_register keeps at
--     most one approved version per id). A snapshot N is the set that was 'approved' when N
--     became the newest committed snapshot, so keeping the 'approved' set unique at every
--     commit keeps every snapshot a session can record unique too.
--   * careers_tie_priority_live: CHECK that an approved row has a tie_priority. Drafts may
--     leave it empty while being edited; the approval UPDATE (draft -> approved) fails without
--     it. Content is frozen after approval (kb_row_guard compares whole rows with to_jsonb, so
--     the new columns are covered automatically), so a live row can never lose it.
--   * careers_tie_priority_unique_live: EXCLUDE (tie_priority WITH =) WHERE status = 'approved',
--     DEFERRABLE INITIALLY DEFERRED. It is a partial uniqueness rule checked at COMMIT, so one
--     approval batch can swap two careers' numbers, and approving v2 of a career with the same
--     number as v1 works (v1 becomes 'superseded' in the same transaction). Drafts, rejected
--     and superseded rows are not checked. It covers R1 and R2 rows together, so both releases'
--     live views are unique.
--   * The CSV loader checks first and fails with a clear message (missing or repeated number);
--     these constraints are the database backstop.

ALTER TABLE careers
    ADD COLUMN subjects_used text[] NOT NULL DEFAULT '{}',
    ADD COLUMN tie_priority  integer;

ALTER TABLE careers
    ADD CONSTRAINT careers_subjects_used_clean
        CHECK (array_position(subjects_used, NULL) IS NULL
               AND array_position(subjects_used, '') IS NULL),
    ADD CONSTRAINT careers_tie_priority_positive
        CHECK (tie_priority IS NULL OR tie_priority >= 1);

-- NOT VALID first: careers approved before this migration have no tie_priority and cannot be
-- edited (content is frozen). They must be replaced by new approved versions that carry one.
-- The CHECK still applies to every new approval; it is validated below when no such rows remain.
ALTER TABLE careers
    ADD CONSTRAINT careers_tie_priority_live
        CHECK (status <> 'approved' OR tie_priority IS NOT NULL) NOT VALID;

DO $$
DECLARE
  missing integer;
BEGIN
  SELECT count(*) INTO missing FROM public.careers WHERE status = 'approved' AND tie_priority IS NULL;
  IF missing = 0 THEN
    ALTER TABLE public.careers VALIDATE CONSTRAINT careers_tie_priority_live;
  ELSE
    RAISE WARNING 'careers: % live career(s) have no tie_priority. Approve new versions that carry one, then run: ALTER TABLE careers VALIDATE CONSTRAINT careers_tie_priority_live', missing;
  END IF;
END
$$;

ALTER TABLE careers
    ADD CONSTRAINT careers_tie_priority_unique_live
        EXCLUDE USING btree (tie_priority WITH =) WHERE (status = 'approved')
        DEFERRABLE INITIALLY DEFERRED;

COMMENT ON COLUMN careers.subjects_used IS
  'Subjects the career uses (names as in group_subjects / degree_subjects). Tie rule step 3 (19 Dec 2026, Usha).';
COMMENT ON COLUMN careers.tie_priority IS
  'Team-set final tie-break: lower comes first. Required and unique among approved careers. Tie rule step 4 (19 Dec 2026, Usha).';

-- kb_live_careers lists its columns by name (kb_register), so rebuild it to expose the two new
-- columns, with the same column rule and the same grants as 0003/0006.
DROP VIEW kb_live_careers;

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
