-- Dev seed: small, obviously fake data for a local throwaway database.
-- Run as the owner role after `alembic upgrade head`. Everything goes in as DRAFT:
-- the KB approval trigger makes any other status fail, so seeding never publishes.
--
-- The admin users below are fake. Their password_hash values are placeholders that
-- match no password, so they cannot log in. Create real accounts with the bootstrap
-- command (YAA-29), never with this file.

BEGIN;

INSERT INTO admin_user (id, username, password_hash, roles) VALUES
 ('00000000-0000-4000-8000-000000000001', 'dev_editor',
  '$argon2id$v=19$m=65536,t=3,p=4$ZGV2LW9ubHk$bm90LWEtcmVhbC1oYXNoLWRldi1lZGl0b3I', ARRAY['editor']),
 ('00000000-0000-4000-8000-000000000002', 'dev_checker_a',
  '$argon2id$v=19$m=65536,t=3,p=4$ZGV2LW9ubHk$bm90LWEtcmVhbC1oYXNoLWNoZWNrZXItYQ', ARRAY['fact_checker']),
 ('00000000-0000-4000-8000-000000000003', 'dev_checker_b',
  '$argon2id$v=19$m=65536,t=3,p=4$ZGV2LW9ubHk$bm90LWEtcmVhbC1oYXNoLWNoZWNrZXItYg', ARRAY['fact_checker','safety_reviewer'])
ON CONFLICT DO NOTHING;

-- created_by = dev_editor for every row (updated_by defaults to created_by).
INSERT INTO careers (id, title, main_area, second_area, eligible_12th_groups, what_the_work_is,
                     course_ids, exam_ids, skill_ids, subjects_used, tie_priority,
                     source_name, source_url, ai_drafted, created_by, updated_by)
VALUES
 ('CA_DEV_PHYSIO', 'Physiotherapist (dev sample)', 'HLT', 'PPL', ARRAY['maths_bio','pure_sci_bio'],
  'Helps people recover movement after injury.', ARRAY['CO_DEV_BPT'], ARRAY[]::text[], ARRAY['SK_DEV_CARE'],
  ARRAY['Biology','Physics'], 10,
  'Dev sample', 'https://example.org/dev', true,
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001'),
 ('CA_DEV_DATA', 'Data analyst (dev sample)', 'COD', 'NUM', ARRAY['maths_cs','commerce'],
  'Finds patterns in data to help decisions.', ARRAY[]::text[], ARRAY[]::text[], ARRAY['SK_DEV_SQL'],
  ARRAY['Mathematics','Computer Science'], 20,
  'Dev sample', 'https://example.org/dev', true,
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

INSERT INTO career_aliases (id, alias_text, maps_to_career_ids, source_name, created_by, updated_by) VALUES
 ('AL_DEV_YOUTUBER', 'YouTuber', ARRAY['CA_DEV_DATA'], 'Dev sample',
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

INSERT INTO courses (id, name, aliases, level, duration_years, eligible_12th_groups, created_by, updated_by) VALUES
 ('CO_DEV_BPT', 'Bachelor of Physiotherapy (dev sample)', ARRAY['BPT'], 'UG degree', '4.5',
  ARRAY['maths_bio','pure_sci_bio'],
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

INSERT INTO pathway_steps (id, career_id, step_no, step_type, title, text, next_3_months, created_by, updated_by) VALUES
 ('CA_DEV_PHYSIO_S1', 'CA_DEV_PHYSIO', 1, '12th', 'Now in 12th', 'Keep Biology strong.',
  ARRAY['Talk to a physiotherapist about their day','Read the course page on the official site'],
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

INSERT INTO skills (id, name, interest_area, created_by, updated_by) VALUES
 ('SK_DEV_SQL', 'SQL basics (dev sample)', 'COD',
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001'),
 ('SK_DEV_CARE', 'Patient care (dev sample)', 'HLT',
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

INSERT INTO group_subjects (id, group_code, subjects, created_by, updated_by) VALUES
 ('GS_DEV_PURE_SCI', 'pure_sci_bio', ARRAY['Physics','Chemistry','Botany','Zoology'],
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

INSERT INTO interest_items (id, kind, area, text, created_by, updated_by) VALUES
 ('II_DEV_HLT_1', 'activity', 'HLT', 'Give first aid to someone who gets hurt at a college event',
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

INSERT INTO question_options (id, question_code, slot, options, created_by, updated_by) VALUES
 ('QO_DEV_S1_3', 'S1-3', 'exams.preparing',
  '[{"code":"neet","label":"NEET","exam_id":"EX_DEV_NEET"},{"code":"none","label":"None yet"}]',
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

INSERT INTO distress_terms (id, term, level, language, created_by, updated_by) VALUES
 ('DT_DEV_1', 'very stressed', 'stress', 'en',
  '00000000-0000-4000-8000-000000000001', '00000000-0000-4000-8000-000000000001');

COMMIT;
