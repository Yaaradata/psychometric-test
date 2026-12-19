-- 0003 knowledge base: versioned rows, single fact-checker approval enforced in the DB,
-- kb_snapshot, and the kb_live_* views (ADR-0004, ADR-0008, threat model C2/C10).
--
-- Every KB table:
--   * is keyed (id, version) and carries the ADR-0008 governance columns (copied from the
--     _kb_common template below);
--   * is inserted as 'draft' only;
--   * moves draft -> approved | rejected, approved -> superseded, nothing else;
--   * keeps content immutable once it leaves 'draft' (an edit is a new draft version);
--   * is approved only if a DEFERRED constraint trigger confirms, at commit: approved_by is an
--     active fact_checker, approved_by is not in editors (the author and everyone who ever
--     edited the draft, kept by kb_row_guard), the source was opened, and an audit_log 'kb_approve' row for (table, id, version) by that approver was
--     written in the same transaction;
--   * is read by students only through kb_live_<table> (approved, release <= app.release).

-- ---------------------------------------------------------------------------
-- Snapshot counter: one row per change to the live KB. kb_version_from/to on each row
-- give the half-open snapshot range [from, to) in which that row was live, so the
-- builder can rebuild kb_snapshot(N) for replay (ADR-0004).
-- ---------------------------------------------------------------------------
CREATE TABLE kb_snapshot (
    version      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at   timestamptz NOT NULL DEFAULT now(),
    cause        text NOT NULL CHECK (cause IN ('approve','retire')),
    table_name   text NOT NULL,
    row_id       text NOT NULL,
    row_version  integer NOT NULL
);

-- Cache key for the KB read service; SECURITY DEFINER so app_student needs no table grant.
CREATE FUNCTION kb_current_snapshot() RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT coalesce(max(version), 0) FROM public.kb_snapshot
$$;

-- The release the reading connection serves. The api sets it per connection
-- (SET app.release = 'R1' | 'R2', from APP_RELEASE); unset or unknown means R1.
CREATE FUNCTION kb_app_release() RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT CASE current_setting('app.release', true) WHEN 'R2' THEN 'R2' ELSE 'R1' END
$$;

-- ---------------------------------------------------------------------------
-- Common governance columns. Used only through CREATE TABLE ... (LIKE _kb_common ...)
-- and dropped at the end of this migration.
-- ---------------------------------------------------------------------------
CREATE TABLE _kb_common (
    id                 text NOT NULL CHECK (id ~ '^[A-Za-z0-9_.-]{1,80}$'),
    version            integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    status             text NOT NULL DEFAULT 'draft'
                       CHECK (status IN ('draft','approved','rejected','superseded')),
    release            text NOT NULL DEFAULT 'R1' CHECK (release IN ('R1','R2')),
    ai_drafted         boolean NOT NULL DEFAULT false,
    source_name        text,
    source_url         text CHECK (source_url ~ '^https?://[^\s]+$'),
    source_url_opened  boolean NOT NULL DEFAULT false,
    checked_by         uuid,
    checked_on         date,
    content_sha        text CHECK (content_sha ~ '^[0-9a-f]{64}$'),   -- import no-op detection
    rejected_reason    text CHECK (char_length(rejected_reason) <= 500),
    created_by         uuid NOT NULL,
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_by         uuid NOT NULL,
    updated_at         timestamptz NOT NULL DEFAULT now(),
    -- Everyone who authored or edited this (id, version): created_by on insert, then each
    -- draft edit's updated_by is appended. Maintained by kb_row_guard only (caller values are
    -- ignored); the approver must not be in it (SELF_APPROVAL, security review RC1).
    editors            uuid[] NOT NULL DEFAULT '{}',
    approved_by        uuid,
    approved_at        timestamptz,
    superseded_at      timestamptz,
    kb_version_from    bigint,
    kb_version_to      bigint,
    CONSTRAINT kb_approved_fields CHECK (
      status NOT IN ('approved','superseded')
      OR (approved_by IS NOT NULL AND approved_at IS NOT NULL AND kb_version_from IS NOT NULL)),
    CONSTRAINT kb_superseded_fields CHECK (
      status <> 'superseded' OR (superseded_at IS NOT NULL AND kb_version_to IS NOT NULL)),
    CONSTRAINT kb_draft_fields CHECK (
      status <> 'draft' OR (approved_by IS NULL AND approved_at IS NULL
                            AND kb_version_from IS NULL AND kb_version_to IS NULL))
);

-- ---------------------------------------------------------------------------
-- The 21 KB tables (KbTableName in api/openapi.yaml). Cross-row references are
-- stored as ids (not FKs) because targets are versioned; the admin service checks
-- that they resolve to approved rows, or rows approved in the same batch (ADR-0008).
-- ---------------------------------------------------------------------------

CREATE TABLE careers (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    title                 text NOT NULL CHECK (char_length(title) <= 120),
    main_area             text NOT NULL REFERENCES interest_area(code),
    second_area           text REFERENCES interest_area(code),
    eligible_12th_groups  text[] NOT NULL DEFAULT '{}' CHECK (valid_group_codes(eligible_12th_groups)),
    what_the_work_is      text NOT NULL,
    a_day_in_the_job      text,
    typical_start         text,
    years_until_earning   text,                       -- free text, e.g. '4.5 years study + 1 year internship'
    nco_code              text,                       -- NCO-2015; NULL until looked up
    course_ids            text[] NOT NULL DEFAULT '{}',
    exam_ids              text[] NOT NULL DEFAULT '{}',
    skill_ids             text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (id, version),
    CHECK (second_area IS DISTINCT FROM main_area)
);
CREATE INDEX careers_title_trgm ON careers USING gin (lower(title) gin_trgm_ops);

-- Aliases map everyday words ('YouTuber') to one or more real careers (Q&A rev 4, ADR-0011).
CREATE TABLE career_aliases (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    alias_text          text NOT NULL CHECK (char_length(alias_text) <= 120),
    maps_to_career_ids  text[] NOT NULL CHECK (cardinality(maps_to_career_ids) BETWEEN 1 AND 3),
    note                text,
    PRIMARY KEY (id, version)
);
CREATE INDEX career_aliases_text_trgm ON career_aliases USING gin (lower(alias_text) gin_trgm_ops);

CREATE TABLE courses (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    name                  text NOT NULL,
    aliases               text[] NOT NULL DEFAULT '{}',          -- e.g. BPT, B.P.T.
    level                 text NOT NULL,                         -- e.g. 'UG degree', 'Diploma'
    duration_years        text,                                  -- free text, e.g. '4.5 + 1 year internship'
    eligible_12th_groups  text[] NOT NULL DEFAULT '{}' CHECK (valid_group_codes(eligible_12th_groups)),
    entrance_exam_ids     text[] NOT NULL DEFAULT '{}',
    regulator_or_body     text,
    PRIMARY KEY (id, version)
);

CREATE TABLE entrance_exams (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    name                text NOT NULL,
    conducting_body     text,
    used_for            text,
    subjects_tested     text,
    eligibility_basics  text,
    dates_note          text NOT NULL DEFAULT 'Check the official website for this year''s dates',
    PRIMARY KEY (id, version)
);

-- Pathway steps per career, with the "next 3 months" action templates (Q&A rev 4).
CREATE TABLE pathway_steps (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    career_id            text NOT NULL,
    step_no              smallint NOT NULL CHECK (step_no BETWEEN 1 AND 20),
    step_type            text NOT NULL,                     -- e.g. '12th', 'entrance', 'degree', 'skill', 'first_job'
    applies_to_stages    text[] NOT NULL DEFAULT '{}' CHECK (valid_stage_codes(applies_to_stages)),
    title                text NOT NULL,
    text                 text NOT NULL,
    course_or_skill_ids  text[] NOT NULL DEFAULT '{}',
    exam_ids             text[] NOT NULL DEFAULT '{}',
    next_3_months        text[] NOT NULL DEFAULT '{}'
                         CHECK (cardinality(next_3_months) <= 5),   -- action template lines
    PRIMARY KEY (id, version)
);
CREATE INDEX pathway_steps_career_idx ON pathway_steps (career_id, step_no);

CREATE TABLE skills (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    name             text NOT NULL,
    interest_area    text REFERENCES interest_area(code),
    where_to_learn   text,
    PRIMARY KEY (id, version)
);

CREATE TABLE deep_dive_sets (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    career_id     text NOT NULL,
    q_no          smallint NOT NULL CHECK (q_no BETWEEN 1 AND 10),
    question      text NOT NULL CHECK (char_length(question) <= 300),
    options       text[] NOT NULL CHECK (cardinality(options) BETWEEN 2 AND 5),
    fits_answer   text,                                  -- the option that fits the career
    concern_tag   text,                                  -- e.g. long_study, exam_pressure
    PRIMARY KEY (id, version)
);
CREATE INDEX deep_dive_sets_career_idx ON deep_dive_sets (career_id, q_no);

-- Subjects studied in each 12th group (incl. Pure Science).
CREATE TABLE group_subjects (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    group_code  text NOT NULL REFERENCES twelfth_group(code),
    subjects    text[] NOT NULL CHECK (cardinality(subjects) >= 1),
    PRIMARY KEY (id, version)
);

CREATE TABLE degrees (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    name            text NOT NULL,
    aliases         text[] NOT NULL DEFAULT '{}',        -- for degree matching; misses go to missing_degree_log
    level           text NOT NULL,
    duration_years  text,
    field           text,
    PRIMARY KEY (id, version)
);
CREATE INDEX degrees_name_trgm ON degrees USING gin (lower(name) gin_trgm_ops);

CREATE TABLE degree_subjects (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    degree_id      text NOT NULL,
    subject        text NOT NULL,
    year_no        smallint CHECK (year_no BETWEEN 1 AND 6),
    interest_area  text REFERENCES interest_area(code),
    skill_ids      text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (id, version)
);
CREATE INDEX degree_subjects_degree_idx ON degree_subjects (degree_id);

CREATE TABLE internship_types (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    name            text NOT NULL,
    description     text NOT NULL,
    interest_areas  text[] NOT NULL DEFAULT '{}' CHECK (valid_area_codes(interest_areas)),
    career_ids      text[] NOT NULL DEFAULT '{}',
    degree_ids      text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (id, version)
);

-- Interest quiz items (activity and strength). Scoring is fixed by the quiz engine:
-- love 2, okay 1, not_for_me 0, never_tried 0 (enforced on quiz_response in 0004).
CREATE TABLE interest_items (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    kind        text NOT NULL CHECK (kind IN ('activity','strength')),
    area        text NOT NULL REFERENCES interest_area(code),
    pool        text NOT NULL DEFAULT 'core' CHECK (pool IN ('core','extra')),
    text        text NOT NULL CHECK (char_length(text) <= 200),
    sort_order  smallint NOT NULL DEFAULT 0,
    PRIMARY KEY (id, version)
);

CREATE TABLE tie_breakers (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    area_a    text NOT NULL REFERENCES interest_area(code),
    area_b    text NOT NULL REFERENCES interest_area(code),
    choice_a  text NOT NULL,
    choice_b  text NOT NULL,
    PRIMARY KEY (id, version),
    CHECK (area_a <> area_b)
);

-- Next-action templates used by the builder (by stage / concern / area).
CREATE TABLE action_templates (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    applies_to_stages  text[] NOT NULL DEFAULT '{}' CHECK (valid_stage_codes(applies_to_stages)),
    trigger_code       text NOT NULL,                 -- rule key the builder matches on
    text               text NOT NULL CHECK (char_length(text) <= 300),
    PRIMARY KEY (id, version)
);

CREATE TABLE worry_lines (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    concern_code  text NOT NULL CHECK (concern_code IN
                    ('hard_subject_in_exam','long_study','earn_soon_conflict','reality_check_no','high_competition')),
    text          text NOT NULL CHECK (char_length(text) <= 300),
    PRIMARY KEY (id, version)
);

CREATE TABLE talk_it_over_questions (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    topic              text NOT NULL,
    applies_to_stages  text[] NOT NULL DEFAULT '{}' CHECK (valid_stage_codes(applies_to_stages)),
    text               text NOT NULL CHECK (char_length(text) <= 300),
    PRIMARY KEY (id, version)
);

CREATE TABLE banned_phrases (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    phrase      text NOT NULL,
    match_type  text NOT NULL DEFAULT 'substring' CHECK (match_type IN ('substring','word','regex')),
    applies_to  text[] NOT NULL DEFAULT ARRAY['word','understand','report']
                CHECK (applies_to <@ ARRAY['word','understand','report']::text[]),
    PRIMARY KEY (id, version)
);

CREATE TABLE distress_terms (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    term        text NOT NULL,
    level       text NOT NULL CHECK (level IN ('stress','self_harm')),
    language    text NOT NULL CHECK (language IN ('en','ta','tanglish')),
    match_type  text NOT NULL DEFAULT 'substring' CHECK (match_type IN ('substring','word','regex')),
    PRIMARY KEY (id, version)
);

-- Fallback report: one template text per report part (1-7), optionally per stage.
CREATE TABLE report_template (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    part_no            smallint NOT NULL CHECK (part_no BETWEEN 1 AND 7),
    applies_to_stages  text[] NOT NULL DEFAULT '{}' CHECK (valid_stage_codes(applies_to_stages)),
    template_text      text NOT NULL,                 -- placeholders like {career_title}, filled from the container
    PRIMARY KEY (id, version)
);

-- Button lists for tap questions, incl. the exam button lists (S1-3, S2-3, S4-5; Q&A rev 4).
-- options: [{"code": "...", "label": "...", "exam_id": "EX_..."?}, ...]
CREATE TABLE question_options (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    question_code  text NOT NULL,                     -- e.g. 'S1-3'
    slot           text,                              -- e.g. 'exams.preparing'
    options        jsonb NOT NULL CHECK (jsonb_typeof(options) = 'array' AND jsonb_array_length(options) BETWEEN 1 AND 20),
    PRIMARY KEY (id, version)
);
CREATE INDEX question_options_code_idx ON question_options (question_code);

CREATE TABLE distress_screen_text (
    LIKE _kb_common INCLUDING DEFAULTS INCLUDING CONSTRAINTS,
    level   text NOT NULL CHECK (level IN ('stress','self_harm','any')),
    part    text NOT NULL CHECK (part IN ('pause_text','helpline_block','welcome_back','buttons')),
    text    text NOT NULL,
    PRIMARY KEY (id, version)
);

DROP TABLE _kb_common;

-- ---------------------------------------------------------------------------
-- Integrity functions
-- ---------------------------------------------------------------------------

CREATE FUNCTION kb_bump_snapshot(p_cause text, p_table text, p_id text, p_version integer)
RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  INSERT INTO public.kb_snapshot (cause, table_name, row_id, row_version)
  VALUES (p_cause, p_table, p_id, p_version)
  RETURNING version
$$;
REVOKE ALL ON FUNCTION kb_bump_snapshot(text, text, text, integer) FROM PUBLIC;

-- Columns an approval may set; everything else must stay as the draft had it.
CREATE FUNCTION kb_strip_approval(r jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE AS $$
  SELECT r - ARRAY['status','approved_by','approved_at','checked_by','checked_on',
                   'source_url_opened','kb_version_from','updated_at']
$$;

CREATE FUNCTION kb_row_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
  snap bigint;
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status <> 'draft' THEN
      RAISE EXCEPTION 'KB rows must be inserted as draft (%.% v%)', TG_TABLE_NAME, NEW.id, NEW.version
        USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.created_by IS NULL THEN
      RAISE EXCEPTION 'created_by is required (%.% v%)', TG_TABLE_NAME, NEW.id, NEW.version
        USING ERRCODE = 'not_null_violation';
    END IF;
    NEW.updated_by := coalesce(NEW.updated_by, NEW.created_by);
    NEW.editors := CASE WHEN NEW.updated_by = NEW.created_by THEN ARRAY[NEW.created_by]
                        ELSE ARRAY[NEW.created_by, NEW.updated_by] END;
    NEW.created_at := now();
    NEW.updated_at := now();
    NEW.superseded_at := NULL;
    RETURN NEW;
  END IF;

  IF TG_OP = 'DELETE' THEN
    IF OLD.status <> 'draft' THEN
      RAISE EXCEPTION 'only draft KB rows can be deleted (%.% v% is %)', TG_TABLE_NAME, OLD.id, OLD.version, OLD.status
        USING ERRCODE = 'check_violation';
    END IF;
    RETURN OLD;
  END IF;

  -- UPDATE
  IF NEW.id <> OLD.id OR NEW.version <> OLD.version THEN
    RAISE EXCEPTION 'KB row keys are immutable' USING ERRCODE = 'check_violation';
  END IF;

  IF OLD.status = 'draft' AND NEW.status = 'draft' THEN
    -- A draft edit. Authorship is fixed at insert; the caller must name the editor in
    -- updated_by, and every editor is remembered so none of them can approve (RC1).
    IF NEW.created_by IS DISTINCT FROM OLD.created_by OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
      RAISE EXCEPTION 'created_by and created_at are immutable (%.% v%)', TG_TABLE_NAME, NEW.id, NEW.version
        USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.updated_by IS NULL THEN
      RAISE EXCEPTION 'updated_by is required on a draft edit (%.% v%)', TG_TABLE_NAME, NEW.id, NEW.version
        USING ERRCODE = 'not_null_violation';
    END IF;
    NEW.editors := CASE WHEN NEW.updated_by = ANY (OLD.editors) THEN OLD.editors
                        ELSE OLD.editors || NEW.updated_by END;
    NEW.updated_at := now();
    RETURN NEW;
  END IF;

  IF OLD.status = 'draft' AND NEW.status = 'rejected' THEN
    IF (to_jsonb(NEW) - ARRAY['status','rejected_reason','updated_at'])
       <> (to_jsonb(OLD) - ARRAY['status','rejected_reason','updated_at']) THEN
      RAISE EXCEPTION 'reject may only change status and rejected_reason' USING ERRCODE = 'check_violation';
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
  END IF;

  IF OLD.status = 'draft' AND NEW.status = 'approved' THEN
    IF kb_strip_approval(to_jsonb(NEW)) <> kb_strip_approval(to_jsonb(OLD)) THEN
      RAISE EXCEPTION 'approval may not change row content or authorship (%.% v%)', TG_TABLE_NAME, NEW.id, NEW.version
        USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.approved_by IS NULL THEN
      RAISE EXCEPTION 'approved_by is required to approve %.% v%', TG_TABLE_NAME, NEW.id, NEW.version
        USING ERRCODE = 'check_violation';
    END IF;
    NEW.approved_at := now();
    NEW.updated_at  := now();
    snap := kb_bump_snapshot('approve', TG_TABLE_NAME, NEW.id, NEW.version);
    NEW.kb_version_from := snap;
    -- Supersede the previously live version in the same snapshot step.
    PERFORM set_config('kb.supersede_snapshot', snap::text, true);
    EXECUTE format('UPDATE public.%I SET status = ''superseded'' WHERE id = $1 AND status = ''approved''',
                   TG_TABLE_NAME) USING NEW.id;
    PERFORM set_config('kb.supersede_snapshot', '', true);
    RETURN NEW;
  END IF;

  IF OLD.status = 'approved' AND NEW.status = 'superseded' THEN
    IF (to_jsonb(NEW) - ARRAY['status','superseded_at','kb_version_to','updated_at'])
       <> (to_jsonb(OLD) - ARRAY['status','superseded_at','kb_version_to','updated_at']) THEN
      RAISE EXCEPTION 'supersede may only change status' USING ERRCODE = 'check_violation';
    END IF;
    snap := nullif(current_setting('kb.supersede_snapshot', true), '')::bigint;
    IF snap IS NULL THEN                      -- retired without a replacement
      snap := kb_bump_snapshot('retire', TG_TABLE_NAME, OLD.id, OLD.version);
    END IF;
    NEW.superseded_at := now();
    NEW.updated_at    := now();
    NEW.kb_version_to := snap;
    RETURN NEW;
  END IF;

  RAISE EXCEPTION 'KB status change % -> % is not allowed (%.% v%); edits create a new draft version',
    OLD.status, NEW.status, TG_TABLE_NAME, OLD.id, OLD.version
    USING ERRCODE = 'check_violation';
END
$$;

-- C10: checked at COMMIT, so the audit row may be written before or after the UPDATE.
CREATE FUNCTION kb_approval_check() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
  IF NEW.approved_by IS NULL THEN
    RAISE EXCEPTION 'KB_APPROVAL: approved_by missing for %.% v%', TG_TABLE_NAME, NEW.id, NEW.version
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.admin_user u
                 WHERE u.id = NEW.approved_by AND u.active AND 'fact_checker' = ANY (u.roles)) THEN
    RAISE EXCEPTION 'KB_APPROVAL: approver is not an active fact_checker (%.% v%)', TG_TABLE_NAME, NEW.id, NEW.version
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NEW.approved_by = NEW.created_by OR NEW.approved_by = NEW.updated_by
     OR NEW.approved_by = ANY (NEW.editors) THEN
    RAISE EXCEPTION 'SELF_APPROVAL: approver authored or edited %.% v%', TG_TABLE_NAME, NEW.id, NEW.version
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NOT NEW.source_url_opened OR NEW.checked_on IS NULL THEN
    RAISE EXCEPTION 'KB_APPROVAL: source not opened/checked for %.% v%', TG_TABLE_NAME, NEW.id, NEW.version
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.audit_log a
                 WHERE a.action = 'kb_approve'
                   AND a.target_table = TG_TABLE_NAME
                   AND a.target_id = NEW.id
                   AND a.target_version = NEW.version
                   AND a.actor_admin_id = NEW.approved_by
                   AND a.txid = txid_current()) THEN
    RAISE EXCEPTION 'KB_APPROVAL: no kb_approve audit row in this transaction for %.% v%', TG_TABLE_NAME, NEW.id, NEW.version
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NULL;
END
$$;

-- Attaches FKs, indexes, both triggers and the kb_live_ view to a KB table.
-- Kept (not dropped) so later migrations can add KB tables the same way.
CREATE FUNCTION kb_register(p_table text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
  live_cols text;
BEGIN
  EXECUTE format('ALTER TABLE public.%1$I
      ADD CONSTRAINT %1$s_created_by_fk  FOREIGN KEY (created_by)  REFERENCES public.admin_user(id),
      ADD CONSTRAINT %1$s_updated_by_fk  FOREIGN KEY (updated_by)  REFERENCES public.admin_user(id),
      ADD CONSTRAINT %1$s_approved_by_fk FOREIGN KEY (approved_by) REFERENCES public.admin_user(id),
      ADD CONSTRAINT %1$s_checked_by_fk  FOREIGN KEY (checked_by)  REFERENCES public.admin_user(id)', p_table);

  -- At most one live and one open draft version per id.
  EXECUTE format('CREATE UNIQUE INDEX %1$s_one_approved ON public.%1$I (id) WHERE status = ''approved''', p_table);
  EXECUTE format('CREATE UNIQUE INDEX %1$s_one_draft ON public.%1$I (id) WHERE status = ''draft''', p_table);
  EXECUTE format('CREATE INDEX %1$s_status_idx ON public.%1$I (status, release)', p_table);
  EXECUTE format('CREATE INDEX %1$s_snapshot_idx ON public.%1$I (kb_version_from, kb_version_to)', p_table);

  EXECUTE format('CREATE TRIGGER %1$s_guard BEFORE INSERT OR UPDATE OR DELETE ON public.%1$I
                    FOR EACH ROW EXECUTE FUNCTION public.kb_row_guard()', p_table);
  EXECUTE format('CREATE CONSTRAINT TRIGGER %1$s_approval_check AFTER UPDATE ON public.%1$I
                    DEFERRABLE INITIALLY DEFERRED
                    FOR EACH ROW
                    WHEN (NEW.status = ''approved'' AND OLD.status IS DISTINCT FROM ''approved'')
                    EXECUTE FUNCTION public.kb_approval_check()', p_table);

  -- Student-facing view: content + id/version/release/snapshot + source; no governance
  -- or authorship columns. Runs with the owner's rights (security_invoker = false), so
  -- app_student needs SELECT on the view only.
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
END
$$;

SELECT kb_register(t) FROM unnest(ARRAY[
  'careers','career_aliases','courses','entrance_exams','pathway_steps','skills','deep_dive_sets',
  'group_subjects','degrees','degree_subjects','internship_types','interest_items','tie_breakers',
  'action_templates','worry_lines','talk_it_over_questions','banned_phrases','distress_terms',
  'report_template','question_options','distress_screen_text']) AS t;

-- The list of KB tables, for the admin service, grants and tests.
CREATE VIEW kb_tables AS
SELECT t AS table_name FROM unnest(ARRAY[
  'careers','career_aliases','courses','entrance_exams','pathway_steps','skills','deep_dive_sets',
  'group_subjects','degrees','degree_subjects','internship_types','interest_items','tie_breakers',
  'action_templates','worry_lines','talk_it_over_questions','banned_phrases','distress_terms',
  'report_template','question_options','distress_screen_text']) AS t;
