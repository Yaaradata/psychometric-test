DROP VIEW IF EXISTS kb_tables;
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'careers','career_aliases','courses','entrance_exams','pathway_steps','skills','deep_dive_sets',
    'group_subjects','degrees','degree_subjects','internship_types','interest_items','tie_breakers',
    'action_templates','worry_lines','talk_it_over_questions','banned_phrases','distress_terms',
    'report_template','question_options','distress_screen_text']
  LOOP
    EXECUTE format('DROP VIEW IF EXISTS public.kb_live_%s', t);
    EXECUTE format('DROP TABLE IF EXISTS public.%I', t);
  END LOOP;
END
$$;
DROP FUNCTION IF EXISTS kb_register(text);
DROP FUNCTION IF EXISTS kb_approval_check();
DROP FUNCTION IF EXISTS kb_row_guard();
DROP FUNCTION IF EXISTS kb_strip_approval(jsonb);
DROP FUNCTION IF EXISTS kb_bump_snapshot(text, text, text, integer);
DROP FUNCTION IF EXISTS kb_app_release();
DROP FUNCTION IF EXISTS kb_current_snapshot();
DROP TABLE IF EXISTS kb_snapshot;
