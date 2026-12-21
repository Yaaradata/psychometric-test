-- 0010 down: back to the 0009 schema. Values in the new columns and every glossary row are
-- lost (as in 0007 down). kb_snapshot rows that name 'glossary' stay (history only).
--
-- worry_lines.concern_code becomes NOT NULL again, so the downgrade is refused while any
-- worry line (worry_code set) exists: those rows would lose their only code. Rows can only be
-- removed while they are drafts (kb_row_guard), so retire / delete them deliberately first.

DO $$
DECLARE
  n integer;
BEGIN
  SELECT count(*) INTO n FROM public.worry_lines WHERE worry_code IS NOT NULL;
  IF n > 0 THEN
    RAISE EXCEPTION '0010 down: % worry_lines row(s) have a worry_code and no concern_code; remove them before downgrading', n
      USING ERRCODE = 'object_not_in_prerequisite_state';
  END IF;
END
$$;

-- Views that list the changed columns go first.
DROP VIEW kb_live_entrance_exams, kb_live_worry_lines, kb_live_banned_phrases, kb_live_courses;

-- 5. glossary
CREATE OR REPLACE VIEW kb_tables AS
SELECT t AS table_name FROM unnest(ARRAY[
  'careers','career_aliases','courses','entrance_exams','pathway_steps','skills','deep_dive_sets',
  'group_subjects','degrees','degree_subjects','internship_types','interest_items','tie_breakers',
  'action_templates','worry_lines','talk_it_over_questions','banned_phrases','distress_terms',
  'report_template','question_options','distress_screen_text']) AS t;
DROP VIEW kb_live_glossary;
DROP TABLE glossary;

-- 4. courses
ALTER TABLE courses
    DROP CONSTRAINT courses_degree_first_no_groups,
    DROP COLUMN needs_degree_first;

-- 3. banned_phrases
ALTER TABLE banned_phrases
    DROP CONSTRAINT banned_phrases_reason_len,
    DROP COLUMN reason;

-- 2. worry_lines
ALTER TABLE worry_lines
    DROP CONSTRAINT worry_lines_worry_code_unique_live,
    DROP CONSTRAINT worry_lines_action_len,
    DROP CONSTRAINT worry_lines_label_len,
    DROP CONSTRAINT worry_lines_worry_fields,
    DROP CONSTRAINT worry_lines_one_code,
    DROP CONSTRAINT worry_lines_worry_code_valid,
    DROP COLUMN action,
    DROP COLUMN label,
    DROP COLUMN worry_code;
ALTER TABLE worry_lines ALTER COLUMN concern_code SET NOT NULL;
COMMENT ON COLUMN worry_lines.concern_code IS NULL;

-- 1. entrance_exams
ALTER TABLE entrance_exams
    DROP CONSTRAINT entrance_exams_student_answer_len,
    DROP CONSTRAINT entrance_exams_kind_valid,
    DROP COLUMN student_answer,
    DROP COLUMN high_competition,
    DROP COLUMN kind;

-- Rebuild the four views as 0003 left them, then drop the helper.
SELECT kb_rebuild_live_view(t)
  FROM unnest(ARRAY['entrance_exams','worry_lines','banned_phrases','courses']) AS t;
DROP FUNCTION kb_rebuild_live_view(text);
