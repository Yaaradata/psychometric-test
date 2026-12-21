-- 0010 KB: columns and one table for content/wave1 data the KB tables could not hold
-- (ADR-0013, YAA-104; gaps reported by the KB loader in PR #18 / YAA-59).
--
-- Additive only. No existing column, CHECK or row is removed or changed, except that
-- worry_lines.concern_code becomes nullable (a row is a concern line OR a worry line).
--   1. entrance_exams: kind ('exam' | 'marks_based'), high_competition (yes / no / not set),
--      student_answer (plain answer to "what is X?").
--   2. worry_lines: worry_code (the 7 student worry codes of worry_lines.csv), label, action.
--      Exactly one of concern_code / worry_code is set. At most one live line per worry_code.
--   3. banned_phrases: reason (why the phrase is banned; for reviewers).
--   4. courses: needs_degree_first (the sheet's DEGREE_REQUIRED: MBA, M.Sc, LLB-3, B.Ed ...).
--      Such a course is open to no 12th group: eligible_12th_groups must be empty.
--   5. glossary: new KB table (term, student_answer), registered like the 21 tables in 0003.
-- Not stored, by decision (ADR-0013): career_aliases.ranks (the loader orders
-- maps_to_career_ids by rank instead), deep_dive_sets.old_concern_tag, pathway_steps rows with
-- step_no 101+. distress_terms.language already exists; it gets a sheet column (no DB change).
--
-- Content stays frozen after approval: kb_row_guard compares whole rows with to_jsonb, so the
-- new columns are covered without any trigger change.

-- ---------------------------------------------------------------------------
-- Helper: rebuild kb_live_<table> after its columns change, with the 0003 column rule and the
-- 0006 grants. Kept (like kb_register) so later migrations can reuse it; owner-only.
-- ---------------------------------------------------------------------------
CREATE FUNCTION kb_rebuild_live_view(p_table text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  live_cols text;
BEGIN
  EXECUTE format('DROP VIEW IF EXISTS public.kb_live_%s', p_table);
  SELECT string_agg(quote_ident(a.attname), ', ' ORDER BY a.attnum)
    INTO live_cols
    FROM pg_attribute a
   WHERE a.attrelid = format('public.%I', p_table)::regclass
     AND a.attnum > 0 AND NOT a.attisdropped
     AND a.attname NOT IN ('status','ai_drafted','source_url_opened','checked_by','checked_on',
                           'content_sha','rejected_reason','created_by','created_at','updated_by',
                           'updated_at','editors','approved_by','approved_at','superseded_at','kb_version_to');
  EXECUTE format('CREATE VIEW public.kb_live_%1$s WITH (security_barrier = true) AS
                    SELECT %2$s FROM public.%1$I
                     WHERE status = ''approved'' AND release <= public.kb_app_release()',
                 p_table, live_cols);
  EXECUTE format('GRANT SELECT ON public.kb_live_%s TO app_student', p_table);
  EXECUTE format('GRANT SELECT ON public.kb_live_%s TO app_admin', p_table);
END
$$;
REVOKE ALL ON FUNCTION kb_rebuild_live_view(text) FROM PUBLIC;

-- ---------------------------------------------------------------------------
-- 1. entrance_exams
-- ---------------------------------------------------------------------------
ALTER TABLE entrance_exams
    ADD COLUMN kind             text NOT NULL DEFAULT 'exam',
    ADD COLUMN high_competition boolean,
    ADD COLUMN student_answer   text;

ALTER TABLE entrance_exams
    ADD CONSTRAINT entrance_exams_kind_valid
        CHECK (kind IN ('exam','marks_based')),
    ADD CONSTRAINT entrance_exams_student_answer_len
        CHECK (student_answer IS NULL OR char_length(student_answer) BETWEEN 1 AND 400);

COMMENT ON COLUMN entrance_exams.kind IS
  'exam = a written entrance exam; marks_based = admission on 12th marks, no exam (TNEA, TNGASA, ITI, polytechnic ...). ADR-0013.';
COMMENT ON COLUMN entrance_exams.high_competition IS
  'Sheet high_competition Y/N. NULL = not set by the content team yet (the engine then uses its fallback list; ADR-0013).';
COMMENT ON COLUMN entrance_exams.student_answer IS
  'Plain answer shown when a student asks "what is <exam>?" (max 400 chars). NULL = build the answer from name/body/used_for.';

-- ---------------------------------------------------------------------------
-- 2. worry_lines
-- ---------------------------------------------------------------------------
ALTER TABLE worry_lines ALTER COLUMN concern_code DROP NOT NULL;

ALTER TABLE worry_lines
    ADD COLUMN worry_code text,
    ADD COLUMN label      text,
    ADD COLUMN action     text;

ALTER TABLE worry_lines
    ADD CONSTRAINT worry_lines_worry_code_valid
        CHECK (worry_code IN ('marks','money_fees','family_expectations','dont_know_options',
                              'competition','near_home','other')),
    ADD CONSTRAINT worry_lines_one_code
        CHECK (num_nonnulls(concern_code, worry_code) = 1),
    ADD CONSTRAINT worry_lines_worry_fields
        CHECK (worry_code IS NULL OR (label IS NOT NULL AND action IS NOT NULL)),
    ADD CONSTRAINT worry_lines_label_len
        CHECK (label IS NULL OR char_length(label) BETWEEN 1 AND 60),
    ADD CONSTRAINT worry_lines_action_len
        CHECK (action IS NULL OR char_length(action) BETWEEN 1 AND 300);

-- One live line per worry code, checked at COMMIT (so v2 can replace v1 in one transaction).
ALTER TABLE worry_lines
    ADD CONSTRAINT worry_lines_worry_code_unique_live
        EXCLUDE USING btree (worry_code WITH =) WHERE (status = 'approved' AND worry_code IS NOT NULL)
        DEFERRABLE INITIALLY DEFERRED;

COMMENT ON COLUMN worry_lines.concern_code IS
  'Pathway-fit concern (builder output). NULL for a student worry line (worry_code set). ADR-0013.';
COMMENT ON COLUMN worry_lines.worry_code IS
  'Student worry chosen in the chat (worry_lines.csv worry_code). NULL for a concern line. ADR-0013.';
COMMENT ON COLUMN worry_lines.label IS 'Chip label of the worry, e.g. "Money or fees".';
COMMENT ON COLUMN worry_lines.action IS 'One small next step shown under the worry line in the report.';

-- ---------------------------------------------------------------------------
-- 3. banned_phrases
-- ---------------------------------------------------------------------------
ALTER TABLE banned_phrases
    ADD COLUMN reason text;
ALTER TABLE banned_phrases
    ADD CONSTRAINT banned_phrases_reason_len
        CHECK (reason IS NULL OR char_length(reason) BETWEEN 1 AND 300);
COMMENT ON COLUMN banned_phrases.reason IS 'Why the phrase is banned (for reviewers and the admin tool; the student UI does not show it).';

-- ---------------------------------------------------------------------------
-- 4. courses
-- ---------------------------------------------------------------------------
ALTER TABLE courses
    ADD COLUMN needs_degree_first boolean NOT NULL DEFAULT false;
ALTER TABLE courses
    ADD CONSTRAINT courses_degree_first_no_groups
        CHECK (NOT needs_degree_first OR eligible_12th_groups = '{}');
COMMENT ON COLUMN courses.needs_degree_first IS
  'Sheet DEGREE_REQUIRED: entered after a first degree (MBA, M.Sc, LLB-3, B.Ed ...), so open to no 12th group directly. ADR-0013.';

-- ---------------------------------------------------------------------------
-- 5. glossary (22nd KB table)
-- ---------------------------------------------------------------------------
-- Copy the governance columns and constraints from an existing KB table (0003 dropped its
-- _kb_common template), minus that table's own content columns. LIKE does not copy dropped
-- columns, so glossary gets a clean column list.
CREATE TABLE _kb_common_0010 (LIKE distress_terms INCLUDING DEFAULTS INCLUDING CONSTRAINTS);
ALTER TABLE _kb_common_0010
    DROP COLUMN term, DROP COLUMN level, DROP COLUMN language, DROP COLUMN match_type;

CREATE TABLE glossary (
    LIKE _kb_common_0010 INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    term            text NOT NULL CHECK (char_length(term) BETWEEN 1 AND 80),
    student_answer  text NOT NULL CHECK (char_length(student_answer) BETWEEN 1 AND 400),
    PRIMARY KEY (id, version)
);
DROP TABLE _kb_common_0010;

-- One live entry per term (case-insensitive), checked at COMMIT.
ALTER TABLE glossary
    ADD CONSTRAINT glossary_term_unique_live
        EXCLUDE USING btree (lower(term) WITH =) WHERE (status = 'approved')
        DEFERRABLE INITIALLY DEFERRED;

COMMENT ON TABLE glossary IS
  'Plain answers to "what is <term>?" (ITI, TNEA ...), used by the student-question answer. ADR-0013.';

SELECT kb_register('glossary');

CREATE OR REPLACE VIEW kb_tables AS
SELECT t AS table_name FROM unnest(ARRAY[
  'careers','career_aliases','courses','entrance_exams','pathway_steps','skills','deep_dive_sets',
  'group_subjects','degrees','degree_subjects','internship_types','interest_items','tie_breakers',
  'action_templates','worry_lines','talk_it_over_questions','banned_phrases','distress_terms',
  'report_template','question_options','distress_screen_text','glossary']) AS t;

-- Grants as 0006 gives every KB table.
GRANT SELECT, INSERT, UPDATE ON glossary TO app_admin;
GRANT SELECT ON kb_live_glossary TO app_admin;
GRANT SELECT ON kb_live_glossary TO app_student;

-- ---------------------------------------------------------------------------
-- Live views list their columns by name: rebuild the four changed tables' views.
-- ---------------------------------------------------------------------------
SELECT kb_rebuild_live_view(t)
  FROM unnest(ARRAY['entrance_exams','worry_lines','banned_phrases','courses']) AS t;
