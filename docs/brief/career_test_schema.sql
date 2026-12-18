-- =====================================================================
-- Career test prototype: PostgreSQL 16 schema + sample seed rows
-- Run locally:  docker run -d --name careerdb -e POSTGRES_PASSWORD=dev \
--                 -p 5432:5432 postgres:16
--               psql -h localhost -U postgres -f career_test_schema.sql
-- Three groups of tables:
--   A. The test          (areas, questions, answers, tie-breakers)
--   B. World of work     (careers, courses, colleges, skills and links)
--   C. Students          (sessions, answers, AI calls, reports)
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- fuzzy text search for career ideas

-- ---------------------------------------------------------------------
-- A. THE TEST
-- ---------------------------------------------------------------------

-- The 10 interest areas (our own Indian framework)
CREATE TABLE interest_area (
    code        TEXT PRIMARY KEY,            -- BLD, COD, SCI, HLT, PPL, CRT, BIZ, NUM, GOV, NAT
    name        TEXT NOT NULL,
    description TEXT NOT NULL
);

-- Every question in every part of the test
CREATE TABLE question (
    id            TEXT PRIMARY KEY,          -- e.g. 'A1', 'BLD-1', 'DD-DOCTOR-3', 'STR-COD'
    part          TEXT NOT NULL CHECK (part IN ('intake','clarity','activity','tiebreak','strength','priority','stage','deep_dive','clarifier')),
    pool          TEXT NOT NULL CHECK (pool IN ('intake','core','extra','deep_dive','tiebreak','strength','priority','stage','clarity','clarifier')),
    text          TEXT NOT NULL,             -- what the student reads
    answer_type   TEXT NOT NULL CHECK (answer_type IN ('single','multi','scale_1_5','free_text','district','course')),
    area_code     TEXT REFERENCES interest_area(code),   -- for activity / strength questions
    career_id     TEXT,                      -- for deep-dive questions (FK added below)
    shown_to      TEXT[] NOT NULL DEFAULT ARRAY['all'],  -- stages: studying_12th, finished_12th, ug_1_3, ug_final, graduate, all
    show_if       JSONB,                     -- e.g. {"question":"A1","in":["finished_12th"]}
    fits_answer   TEXT,                      -- deep dives: the option that "fits" the career
    status        TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved','retired')),
    version       INT  NOT NULL DEFAULT 1,
    source_note   TEXT,                      -- who wrote it / where the idea came from
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Answer choices and their points
CREATE TABLE answer_option (
    question_id  TEXT NOT NULL REFERENCES question(id) ON DELETE CASCADE,
    option_code  TEXT NOT NULL,              -- e.g. 'love', 'okay', 'not_for_me', 'never_tried'
    label        TEXT NOT NULL,
    points       NUMERIC NOT NULL DEFAULT 0,
    sort_order   INT NOT NULL DEFAULT 0,
    PRIMARY KEY (question_id, option_code)
);

-- Either/or questions between two areas
CREATE TABLE tiebreaker_pair (
    id        TEXT PRIMARY KEY,              -- e.g. 'TB-BLD-COD-1'
    area_a    TEXT NOT NULL REFERENCES interest_area(code),
    area_b    TEXT NOT NULL REFERENCES interest_area(code),
    choice_a  TEXT NOT NULL,
    choice_b  TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'draft'
);

-- ---------------------------------------------------------------------
-- B. WORLD OF WORK
-- ---------------------------------------------------------------------

CREATE TABLE career (
    id              TEXT PRIMARY KEY,        -- e.g. 'CAR_PHYSIO'
    title           TEXT NOT NULL,           -- Indian job title
    nco_2015_code   TEXT,                    -- National Classification of Occupations 2015
    description     TEXT NOT NULL,           -- what the work involves, in simple words
    main_area       TEXT NOT NULL REFERENCES interest_area(code),
    other_areas     TEXT[] NOT NULL DEFAULT '{}',
    min_education   TEXT,                    -- e.g. 'UG degree', 'Diploma', 'PG'
    years_to_earn   NUMERIC,                 -- typical years of study after 12th before earning
    entrance_exam   TEXT,                    -- e.g. 'NEET'
    source          TEXT,                    -- e.g. 'NCS career info', 'NCO-2015'
    status          TEXT NOT NULL DEFAULT 'draft'
);
CREATE INDEX career_title_trgm ON career USING gin (title gin_trgm_ops);

ALTER TABLE question
    ADD CONSTRAINT question_career_fk FOREIGN KEY (career_id) REFERENCES career(id);

CREATE TABLE course (
    id               TEXT PRIMARY KEY,       -- e.g. 'CRS_BPT'
    name             TEXT NOT NULL,          -- standard name, e.g. 'Bachelor of Physiotherapy'
    aliases          TEXT[] NOT NULL DEFAULT '{}',  -- other spellings in source lists
    level            TEXT NOT NULL CHECK (level IN ('certificate','diploma','ug','pg','integrated')),
    duration_years   NUMERIC NOT NULL,
    stream           TEXT,                   -- e.g. 'Health sciences'
    eligible_groups  TEXT[] NOT NULL DEFAULT '{}',  -- 12th groups: maths_bio, maths_cs, commerce, arts, vocational
    min_marks_pct    NUMERIC,
    entrance_exam    TEXT,
    admission_route  TEXT,                   -- e.g. 'TNGASA', 'TNEA', 'State medical counselling'
    regulator        TEXT,                   -- e.g. 'AICTE', 'NMC', 'INC', 'PCI', 'UGC'
    source           TEXT,
    status           TEXT NOT NULL DEFAULT 'draft'
);

CREATE TABLE career_course (
    career_id   TEXT NOT NULL REFERENCES career(id),
    course_id   TEXT NOT NULL REFERENCES course(id),
    route_type  TEXT NOT NULL CHECK (route_type IN ('direct','one_of_several','needs_pg')),
    PRIMARY KEY (career_id, course_id)
);

CREATE TABLE district (
    name        TEXT PRIMARY KEY,
    state       TEXT NOT NULL DEFAULT 'Tamil Nadu',
    neighbours  TEXT[] NOT NULL DEFAULT '{}' -- for "nearest colleges first"
);

-- Master list: one row per college, keyed by AISHE code
CREATE TABLE college (
    aishe_code            TEXT PRIMARY KEY,  -- e.g. 'C-36988'
    name                  TEXT NOT NULL,
    state                 TEXT NOT NULL,
    district              TEXT,
    management            TEXT,              -- government / aided / self-financing / private
    college_type          TEXT,              -- e.g. 'Arts and Science', 'Engineering'
    affiliated_university TEXT,
    year_established      INT,
    source                TEXT NOT NULL DEFAULT 'AISHE directory',
    data_year             TEXT
);
CREATE INDEX college_name_trgm ON college USING gin (name gin_trgm_ops);

-- Which college offers which course (from TNGASA, TNEA, NMC, INC, PCI ... lists)
CREATE TABLE college_course (
    aishe_code  TEXT NOT NULL REFERENCES college(aishe_code),
    course_id   TEXT NOT NULL REFERENCES course(id),
    seats       INT,
    shift       TEXT,
    data_year   TEXT NOT NULL,               -- e.g. '2026-27'
    source      TEXT NOT NULL,               -- e.g. 'TNGASA seat list 2026-27'
    source_url  TEXT,
    PRIMARY KEY (aishe_code, course_id, data_year)
);

CREATE TABLE course_subject (
    course_id  TEXT NOT NULL REFERENCES course(id),
    subject    TEXT NOT NULL,
    PRIMARY KEY (course_id, subject)
);

CREATE TABLE skill (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    area_code  TEXT REFERENCES interest_area(code)
);

CREATE TABLE career_skill (
    career_id   TEXT NOT NULL REFERENCES career(id),
    skill_id    TEXT NOT NULL REFERENCES skill(id),
    importance  TEXT NOT NULL CHECK (importance IN ('high','medium','low')),
    PRIMARY KEY (career_id, skill_id)
);

CREATE TABLE skill_course (
    skill_id     TEXT NOT NULL REFERENCES skill(id),
    provider     TEXT NOT NULL,              -- e.g. 'Naan Mudhalvan', 'NSQF'
    course_name  TEXT NOT NULL,
    nqr_code     TEXT,
    url          TEXT,
    PRIMARY KEY (skill_id, provider, course_name)
);

-- ---------------------------------------------------------------------
-- C. STUDENTS AND SESSIONS
-- ---------------------------------------------------------------------

CREATE TABLE student (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    parent_consent  BOOLEAN NOT NULL DEFAULT false,   -- required if under 18
    consent_at      TIMESTAMPTZ
    -- no name or phone needed for the prototype
);

CREATE TABLE test_session (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id        UUID NOT NULL REFERENCES student(id),
    stage             TEXT,                  -- from A1
    group_or_degree   TEXT,                  -- from A2 / A2b
    district          TEXT REFERENCES district(name),
    career_idea_text  TEXT,                  -- from A5, as typed
    current_step      TEXT NOT NULL DEFAULT 'intake',
    status            TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress','finished','abandoned')),
    test_version      TEXT NOT NULL DEFAULT 'v0.1',
    started_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at       TIMESTAMPTZ
);

-- Which questions this student saw, in what order, and why
CREATE TABLE session_question (
    session_id   UUID NOT NULL REFERENCES test_session(id) ON DELETE CASCADE,
    question_id  TEXT NOT NULL REFERENCES question(id),
    position     INT NOT NULL,
    chosen_by    TEXT NOT NULL CHECK (chosen_by IN ('core','ai','fallback','rule')),
    ai_reason    TEXT,
    PRIMARY KEY (session_id, question_id)
);

CREATE TABLE session_answer (
    session_id   UUID NOT NULL REFERENCES test_session(id) ON DELETE CASCADE,
    question_id  TEXT NOT NULL REFERENCES question(id),
    option_code  TEXT,
    free_text    TEXT,
    time_ms      INT,
    answered_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, question_id)
);

-- Every AI call, for checking, debugging and cost
CREATE TABLE ai_call (
    id              BIGSERIAL PRIMARY KEY,
    session_id      UUID REFERENCES test_session(id) ON DELETE CASCADE,
    job             TEXT NOT NULL CHECK (job IN ('intake','pick_questions','report','chat')),
    prompt_version  TEXT NOT NULL,
    model           TEXT NOT NULL,           -- exact OpenRouter model id
    input           JSONB NOT NULL,
    output          JSONB,
    passed_checks   BOOLEAN,
    fallback_used   BOOLEAN NOT NULL DEFAULT false,
    latency_ms      INT,
    cost_usd        NUMERIC,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE report (
    session_id      UUID PRIMARY KEY REFERENCES test_session(id) ON DELETE CASCADE,
    area_scores     JSONB NOT NULL,          -- {"HLT":100,"PPL":83,...}
    top_areas       TEXT[] NOT NULL,
    idea_fit        TEXT CHECK (idea_fit IN ('strong','partial','low','none')),
    directions      JSONB NOT NULL,          -- 2 directions: career, course, college ids
    ai_text         JSONB,                   -- AI-written explanation
    template_used   BOOLEAN NOT NULL DEFAULT false,
    clarity_before  INT,
    clarity_after   INT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- =====================================================================
-- SAMPLE SEED ROWS (replace with the content sheet import)
-- =====================================================================

INSERT INTO interest_area (code, name, description) VALUES
 ('BLD','Build and fix','Machines, wiring, construction, repairing things'),
 ('COD','Code and data','Computers, apps, numbers on screens'),
 ('SCI','Discover and test','Experiments, finding out why, science'),
 ('HLT','Heal and care','Looking after people''s health'),
 ('PPL','Teach and support','Teaching, listening, helping people grow'),
 ('CRT','Create and design','Drawing, writing, video, design'),
 ('BIZ','Lead and sell','Persuading, selling, starting things'),
 ('NUM','Organise and account','Records, accounts, planning, banking'),
 ('GOV','Serve and protect','Public service, rules, justice, safety'),
 ('NAT','Grow and nature','Farming, animals, food, environment');

-- Intake question A1
INSERT INTO question (id, part, pool, text, answer_type, status) VALUES
 ('A1','intake','intake','Which describes you?','single','approved');
INSERT INTO answer_option (question_id, option_code, label, sort_order) VALUES
 ('A1','studying_12th','Studying 12th',1),
 ('A1','finished_12th','Just finished 12th',2),
 ('A1','ug_1_3','In college, 1st to 3rd year',3),
 ('A1','ug_final','Final year of college',4),
 ('A1','graduate','Graduated',5);

-- Intake question A2, shown only to 12th students
INSERT INTO question (id, part, pool, text, answer_type, shown_to, show_if, status) VALUES
 ('A2','intake','intake','Which group did you study in 12th?','single',
  ARRAY['studying_12th','finished_12th'],
  '{"question":"A1","in":["studying_12th","finished_12th"]}','approved');
INSERT INTO answer_option (question_id, option_code, label, sort_order) VALUES
 ('A2','maths_bio','Maths and Biology',1),
 ('A2','maths_cs','Maths and Computer Science',2),
 ('A2','commerce','Commerce',3),
 ('A2','arts','Arts',4),
 ('A2','vocational','Vocational',5);

-- A core activity question (HLT area) with the standard 4 answers
INSERT INTO question (id, part, pool, text, answer_type, area_code, status) VALUES
 ('HLT-2','activity','core','Give first aid to someone who gets hurt at a college event','single','HLT','approved');
INSERT INTO answer_option (question_id, option_code, label, points, sort_order) VALUES
 ('HLT-2','love','Love it',2,1),
 ('HLT-2','okay','Okay',1,2),
 ('HLT-2','not_for_me','Not for me',0,3),
 ('HLT-2','never_tried','Never tried',0,4);

-- A career, a course and the link between them
INSERT INTO career (id, title, nco_2015_code, description, main_area, other_areas, min_education, years_to_earn, source) VALUES
 ('CAR_PHYSIO','Physiotherapist',NULL,
  'Helps people recover movement after injury, surgery or illness through exercise and therapy',
  'HLT', ARRAY['PPL'], 'UG degree', 4.5, 'NCS career info (to verify)');

INSERT INTO course (id, name, aliases, level, duration_years, stream, eligible_groups, admission_route, regulator, source) VALUES
 ('CRS_BPT','Bachelor of Physiotherapy', ARRAY['BPT','B.P.T.'], 'ug', 4.5, 'Health sciences',
  ARRAY['maths_bio'], 'State paramedical counselling', 'State health university', 'To verify from prospectus');

INSERT INTO career_course (career_id, course_id, route_type) VALUES
 ('CAR_PHYSIO','CRS_BPT','direct');

-- A deep-dive question for the "doctor" idea needs the career row first
INSERT INTO career (id, title, description, main_area, other_areas, min_education, years_to_earn, entrance_exam, source) VALUES
 ('CAR_DOCTOR_MBBS','Doctor (MBBS)','Diagnoses and treats patients in hospitals and clinics',
  'HLT', ARRAY['SCI'], 'UG degree (MBBS)', 5.5, 'NEET', 'NCS career info (to verify)');
INSERT INTO question (id, part, pool, text, answer_type, career_id, fits_answer, status) VALUES
 ('DD-DOCTOR-1','deep_dive','deep_dive','Are you comfortable seeing blood, injuries and very sick people?','single','CAR_DOCTOR_MBBS','yes','approved');
INSERT INTO answer_option (question_id, option_code, label, sort_order) VALUES
 ('DD-DOCTOR-1','yes','Yes',1),
 ('DD-DOCTOR-1','not_sure','Not sure',2),
 ('DD-DOCTOR-1','no','No',3);
