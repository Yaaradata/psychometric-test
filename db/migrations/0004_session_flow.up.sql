-- 0004 anonymous session and flow tables (ADR-0003, ADR-0004, ADR-0006, ADR-0012).
-- No personal data: there is no column for a name, phone, email, address, gender, caste,
-- religion or income. Free text is stored only after masking (ADR-0009), and only in the
-- *_masked columns.

CREATE TABLE session (
    id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),   -- internal only
    token_hash               bytea UNIQUE CHECK (octet_length(token_hash) = 32),          -- sha256(token); NULL = revoked
    resume_code_hash         bytea NOT NULL UNIQUE CHECK (octet_length(resume_code_hash) = 32), -- HMAC-SHA256(pepper, code)
    state                    text NOT NULL DEFAULT 'NEW' CHECK (state IN (
                               'NEW','STAGE','CLARITY_BEFORE','CONVERSATION','CONFIRMATION','QUIZ','TIE_BREAK',
                               'REALITY_CHECK','BUILDING','REPORT','DONE','PAUSED_DISTRESS','EXPIRED')),
    paused_from_state        text,                                          -- state to return to after a distress pause
    distress_level           text CHECK (distress_level IN ('stress','self_harm')),
    resume_armed_at          timestamptz,                                   -- set by a fresh GET /sessions/me (C3)
    mode                     text NOT NULL DEFAULT 'ai' CHECK (mode IN ('ai','tap_only')),
    mode_reason              text CHECK (mode_reason IN ('cap','breaker','ai_disabled','ai_failures','off_topic')),
    release                  text NOT NULL DEFAULT 'R1' CHECK (release IN ('R1','R2')),
    stage                    text CHECK (stage IN ('studying_12th','finished_12th','college_1_3','final_year')),
    current_slot             text,
    last_seq                 integer NOT NULL DEFAULT 0 CHECK (last_seq >= 0),             -- ADR-0012
    questions_used           smallint NOT NULL DEFAULT 0 CHECK (questions_used BETWEEN 0 AND 13),   -- 12 + 1
    ai_calls_used            smallint NOT NULL DEFAULT 0 CHECK (ai_calls_used BETWEEN 0 AND 20),
    report_call_used         boolean NOT NULL DEFAULT false,                -- the 1 reserved report call
    student_questions_used   smallint NOT NULL DEFAULT 0 CHECK (student_questions_used BETWEEN 0 AND 3),
    off_topic_streak         smallint NOT NULL DEFAULT 0 CHECK (off_topic_streak BETWEEN 0 AND 2),
    conversation_started_at  timestamptz,                                   -- for the 6:00 clock
    test_version             text,                                          -- frozen at BUILDING
    trace_ref                uuid NOT NULL DEFAULT gen_random_uuid(),       -- for a future tracer; never the id
    created_at               timestamptz NOT NULL DEFAULT now(),
    last_activity_at         timestamptz NOT NULL DEFAULT now(),
    expires_at               timestamptz NOT NULL,                          -- last_activity_at + 7 days (trigger)
    revoked_at               timestamptz,
    finished_at              timestamptz,
    CHECK (state <> 'PAUSED_DISTRESS' OR (distress_level IS NOT NULL AND paused_from_state IS NOT NULL)),
    CHECK (mode = 'ai' OR mode_reason IS NOT NULL)
);
CREATE INDEX session_expires_idx ON session (expires_at);

-- Sliding 7-day expiry, recomputed on every write.
CREATE FUNCTION session_touch() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.expires_at := NEW.last_activity_at + interval '7 days';
  RETURN NEW;
END
$$;
CREATE TRIGGER session_touch BEFORE INSERT OR UPDATE OF last_activity_at ON session
  FOR EACH ROW EXECUTE FUNCTION session_touch();

CREATE TABLE session_event (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id  uuid NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    at          timestamptz NOT NULL DEFAULT now(),
    kind        text NOT NULL CHECK (kind IN (
                  'created','state_change','mode_switch','fallback','distress_pause','distress_resume',
                  'token_revoked','resumed_by_code','expired','report_built')),
    from_state  text,
    to_state    text,
    reason      text,
    detail      jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(detail) = 'object')
);
CREATE INDEX session_event_session_idx ON session_event (session_id, at);
CREATE INDEX session_event_kind_idx ON session_event (kind, at);

-- Every student write, keyed for idempotency (ADR-0012). `response` is the stored
-- SessionView returned again on replay.
CREATE TABLE turn (
    session_id      uuid NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    client_seq      integer NOT NULL CHECK (client_seq >= 1),
    kind            text NOT NULL CHECK (kind IN (
                      'answer','quiz','confirm','rating','continue','distress_resume')),
    slot            text,
    input           text CHECK (input IN ('tap','text','skip')),
    value_code      text,
    text_masked     text CHECK (char_length(text_masked) <= 1000),    -- masked only (ADR-0009)
    wording_source  text CHECK (wording_source IN ('ai','standard')), -- how the question was worded
    response        jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, client_seq),
    CHECK (input IS DISTINCT FROM 'text' OR text_masked IS NOT NULL)
);

-- Slot answers, saved per answer, with attempts (2 per slot) and confirmation status.
CREATE TABLE slot_state (
    session_id      uuid NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    slot            text NOT NULL,                       -- e.g. 'education.group'
    status          text NOT NULL DEFAULT 'open' CHECK (status IN (
                      'open','filled','skipped','dont_know','unclear','not_applicable')),
    attempts        smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 2),
    value           jsonb,                               -- allowed codes only, never raw text
    filled_by       text CHECK (filled_by IN ('tap','text','multi_fill','confirmation')),
    confidence      numeric(3,2) CHECK (confidence BETWEEN 0 AND 1),
    clarifier_used  boolean NOT NULL DEFAULT false,      -- 1 clarifier per slot
    confirmed       boolean NOT NULL DEFAULT false,
    last_seq        integer,                             -- turn that last changed it
    updated_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, slot),
    CHECK (status <> 'filled' OR value IS NOT NULL)
);

-- The confirmation round (one per session).
CREATE TABLE confirmation_round (
    session_id    uuid PRIMARY KEY REFERENCES session(id) ON DELETE CASCADE,
    shown_at      timestamptz NOT NULL DEFAULT now(),
    summary       jsonb NOT NULL,                        -- what was read back to the student
    idea_choices  text[] NOT NULL DEFAULT '{}' CHECK (cardinality(idea_choices) <= 3),   -- matched career ids
    idea_choice   text,                                  -- a career id from idea_choices, or 'none'
    corrections   jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(corrections) = 'array'),
    confirmed_at  timestamptz,
    CHECK (idea_choice IS NULL OR idea_choice = 'none' OR idea_choice = ANY (idea_choices))
);

-- The structured profile (brief JSON) plus one version string covering quiz, KB,
-- rules and prompts (Q&A rev 4).
CREATE TABLE profile (
    session_id       uuid PRIMARY KEY REFERENCES session(id) ON DELETE CASCADE,
    profile          jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(profile) = 'object'),
    profile_version  text NOT NULL CHECK (char_length(profile_version) BETWEEN 1 AND 200),
    updated_at       timestamptz NOT NULL DEFAULT now()
);

-- Quiz, tie-breaker and reality-check answers. Activity items score 2/1/0/0.
CREATE TABLE quiz_response (
    session_id    uuid NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    item_id       text NOT NULL,
    item_version  integer NOT NULL CHECK (item_version >= 1),
    kind          text NOT NULL CHECK (kind IN ('activity','strength','tie_breaker','reality_check')),
    area          text REFERENCES interest_area(code),
    value         text NOT NULL CHECK (value IN ('love','okay','not_for_me','never_tried',
                                                 'strong','average','not_yet','a','b','yes','not_sure','no')),
    points        smallint,
    client_seq    integer NOT NULL CHECK (client_seq >= 1),
    answered_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, item_id),
    CONSTRAINT quiz_response_value_kind CHECK (
         (kind = 'activity'      AND value IN ('love','okay','not_for_me','never_tried'))
      OR (kind = 'strength'      AND value IN ('strong','average','not_yet'))
      OR (kind = 'tie_breaker'   AND value IN ('a','b'))
      OR (kind = 'reality_check' AND value IN ('yes','not_sure','no'))),
    CONSTRAINT quiz_response_activity_points CHECK (
      kind <> 'activity' OR points = CASE value WHEN 'love' THEN 2 WHEN 'okay' THEN 1 ELSE 0 END),
    CONSTRAINT quiz_response_area CHECK (kind NOT IN ('activity','strength') OR area IS NOT NULL)
);

-- Per-area result of the quiz engine.
CREATE TABLE interest_score (
    session_id       uuid NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    area             text NOT NULL REFERENCES interest_area(code),
    raw_points       smallint NOT NULL CHECK (raw_points >= 0),
    max_points       smallint NOT NULL CHECK (max_points > 0),
    score            smallint NOT NULL CHECK (score BETWEEN 0 AND 100),
    band             text CHECK (band IN ('high','medium','low')),
    rank             smallint NOT NULL CHECK (rank BETWEEN 1 AND 10),
    worth_exploring  boolean NOT NULL DEFAULT false,
    tie_break        text CHECK (tie_break IN ('normal','knockout')),
    PRIMARY KEY (session_id, area),
    UNIQUE (session_id, rank),
    CHECK (raw_points <= max_points)
);

-- Builder output (ADR-0004). One final result per session; preliminary runs for the
-- reality check are kept too.
CREATE TABLE pathway_result (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id     uuid NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    kind           text NOT NULL CHECK (kind IN ('preliminary','final')),
    container      jsonb NOT NULL CHECK (jsonb_typeof(container) = 'object'),
    input_hash     text NOT NULL CHECK (input_hash ~ '^[0-9a-f]{64}$'),
    output_hash    text NOT NULL CHECK (output_hash ~ '^[0-9a-f]{64}$'),
    kb_version     bigint NOT NULL CHECK (kb_version >= 0),
    rules_version  text NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX pathway_result_session_idx ON pathway_result (session_id);
CREATE UNIQUE INDEX pathway_result_one_final ON pathway_result (session_id) WHERE kind = 'final';

-- The 7-part report. source = 'template' means the template fallback was used.
CREATE TABLE report (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),   -- report_id
    session_id         uuid NOT NULL UNIQUE REFERENCES session(id) ON DELETE CASCADE,
    pathway_result_id  uuid NOT NULL REFERENCES pathway_result(id),
    source             text NOT NULL CHECK (source IN ('ai','template')),
    template_fallback  boolean GENERATED ALWAYS AS (source = 'template') STORED,
    test_version       text NOT NULL,
    parts              jsonb NOT NULL CHECK (jsonb_typeof(parts) = 'array'),
    questions          jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(questions) = 'array'),
    nudge              text,
    created_at         timestamptz NOT NULL DEFAULT now()
);

-- Clarity before/after and "sounds like you" (1-5, last value wins).
CREATE TABLE rating (
    session_id  uuid NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    kind        text NOT NULL CHECK (kind IN ('clarity_before','clarity_after','sounds_like_you')),
    value       smallint NOT NULL CHECK (value BETWEEN 1 AND 5),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, kind)
);
