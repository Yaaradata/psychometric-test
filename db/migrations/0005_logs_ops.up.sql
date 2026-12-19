-- 0005 AI call log, rate limits, security events, distress flags and review logs
-- (ADR-0002, ADR-0007, ADR-0008, ADR-0010, ADR-0011, architecture §7).

-- One row per gateway HTTP attempt (ai-call-design.md §9). input_masked and output
-- are nulled by the purge job after 30 days; metric columns are kept.
CREATE TABLE ai_call (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id         uuid REFERENCES session(id) ON DELETE SET NULL,
    trace_ref          uuid,
    job                text NOT NULL CHECK (job IN ('word','understand','report')),
    slot               text,
    attempt            smallint NOT NULL CHECK (attempt IN (1, 2)),
    model_requested    text NOT NULL,
    model_used         text,
    provider_used      text,
    prompt_version     text NOT NULL,
    prompt_sha         text NOT NULL CHECK (prompt_sha ~ '^[0-9a-f]{64}$'),
    masker_version     text NOT NULL,
    input_masked       jsonb,
    input_sha          text NOT NULL CHECK (input_sha ~ '^[0-9a-f]{64}$'),
    output             jsonb,
    status             text NOT NULL CHECK (status IN ('ok','timeout','error','invalid','rejected_provider',
                                                       'skipped_budget','skipped_breaker','skipped_disabled')),
    http_status        smallint,
    error_code         text,
    validation_errors  text[] NOT NULL DEFAULT '{}',
    latency_ms         integer CHECK (latency_ms >= 0),
    tokens_in          integer CHECK (tokens_in >= 0),
    tokens_out         integer CHECK (tokens_out >= 0),
    cost_usd           numeric(10,6) CHECK (cost_usd >= 0),
    fallback           text NOT NULL DEFAULT 'none' CHECK (fallback IN (
                         'none','standard_wording','unclear','tap_only','template','i_dont_know')),
    created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ai_call_session_idx ON ai_call (session_id);
CREATE INDEX ai_call_created_idx ON ai_call (created_at);

-- Fixed-window counters (ADR-0010). key_hash is a domain-separated HMAC; no raw IPs.
CREATE TABLE rate_limit (
    bucket        text NOT NULL CHECK (bucket IN (
                    'resume_ip','resume_wrong_global','admin_login','session_create_ip','ai_global')),
    key_hash      bytea NOT NULL CHECK (octet_length(key_hash) = 32),
    window_start  timestamptz NOT NULL,
    count         integer NOT NULL DEFAULT 0 CHECK (count >= 0),
    locked_until  timestamptz,
    PRIMARY KEY (bucket, key_hash, window_start)
);
CREATE INDEX rate_limit_window_idx ON rate_limit (window_start);

-- Security signals for the dashboard; no IPs, no session ids. One row per kind per window.
CREATE TABLE security_event (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind          text NOT NULL CHECK (kind IN ('resume_bruteforce_suspected','ai_breaker_open','admin_lockout')),
    at            timestamptz NOT NULL DEFAULT now(),
    window_start  timestamptz NOT NULL,
    count         integer CHECK (count >= 0),
    detail        jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(detail) = 'object'),
    UNIQUE (kind, window_start)
);
CREATE INDEX security_event_at_idx ON security_event (at);

-- Distress flags for the safety review. Deliberately NO session_id, NO foreign key to
-- session, no resume code and no time of day (C10, threat model I6). Deleted after 90 days.
CREATE TABLE distress_flag (
    flag_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    level           text NOT NULL CHECK (level IN ('stress','self_harm')),
    source          text NOT NULL CHECK (source IN ('word_list','ai','both')),
    masked_excerpt  varchar(200) NOT NULL,
    stage           text CHECK (stage IN ('studying_12th','finished_12th','college_1_3','final_year')),
    question        text,                                  -- slot/question code where it happened
    created_on      date NOT NULL DEFAULT current_date,
    reviewed        boolean NOT NULL DEFAULT false,
    reviewed_on     date,
    CHECK (reviewed = (reviewed_on IS NOT NULL))
);
CREATE INDEX distress_flag_created_idx ON distress_flag (created_on);

-- Review logs (FR-52, KB-9): no session ids. Masked text only.
CREATE TABLE unmatched_idea_log (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    idea_text_masked text NOT NULL CHECK (char_length(idea_text_masked) <= 1000),
    stage            text CHECK (stage IN ('studying_12th','finished_12th','college_1_3','final_year')),
    group_code       text REFERENCES twelfth_group(code),
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX unmatched_idea_log_created_idx ON unmatched_idea_log (created_at);

CREATE TABLE missing_degree_log (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    degree_text_masked text NOT NULL CHECK (char_length(degree_text_masked) <= 1000),
    stage              text CHECK (stage IN ('studying_12th','finished_12th','college_1_3','final_year')),
    created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX missing_degree_log_created_idx ON missing_degree_log (created_at);

CREATE TABLE student_question_log (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    question_masked   text NOT NULL CHECK (char_length(question_masked) <= 1000),
    stage             text CHECK (stage IN ('studying_12th','finished_12th','college_1_3','final_year')),
    slot              text,
    answered          boolean NOT NULL,                    -- false = "I don't have that information yet."
    kb_ids_used       text[] NOT NULL DEFAULT '{}',
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX student_question_log_created_idx ON student_question_log (created_at);
