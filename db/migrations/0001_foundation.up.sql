-- 0001 foundation: extensions, runtime roles, reference lookups, app config.
-- Runs as the owner role (DATABASE_URL). Never run against the shared PostgreSQL.

CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid(), digest()
CREATE EXTENSION IF NOT EXISTS pg_trgm;    -- career idea matching (ADR-0011)

-- Runtime roles (C1). Created NOLOGIN; the DevOps bootstrap step gives them LOGIN and a
-- password taken from DATABASE_URL_STUDENT / DATABASE_URL_ADMIN. No secret lives here.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_student') THEN
    CREATE ROLE app_student NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_admin') THEN
    CREATE ROLE app_admin NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
  END IF;
END
$$;

-- Nobody but the owner creates objects in public.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO app_student, app_admin;

-- ---------------------------------------------------------------------------
-- Reference lookups (fixed codes, not KB content, so not versioned/approved)
-- ---------------------------------------------------------------------------

-- The 10 interest areas (framework.md). Codes are fixed; labels shown to students
-- come from approved KB text.
CREATE TABLE interest_area (
    code        text PRIMARY KEY CHECK (code IN ('BLD','COD','SCI','HLT','PPL','CRT','BIZ','NUM','GOV','NAT')),
    name        text NOT NULL,
    sort_order  smallint NOT NULL UNIQUE
);

INSERT INTO interest_area (code, name, sort_order) VALUES
 ('BLD','Build and fix',1), ('COD','Code and data',2), ('SCI','Discover and test',3),
 ('HLT','Heal and care',4), ('PPL','Teach and support',5), ('CRT','Create and design',6),
 ('BIZ','Lead and sell',7), ('NUM','Organise and account',8), ('GOV','Serve and protect',9),
 ('NAT','Grow and nature',10);

-- 12th groups (Q&A rev 4 adds Pure Science). Lower-case codes match the
-- `education.group` slot values in ai-call-design.md; the CSV importer lower-cases.
CREATE TABLE twelfth_group (
    code        text PRIMARY KEY,
    name        text NOT NULL,
    sort_order  smallint NOT NULL UNIQUE
);

INSERT INTO twelfth_group (code, name, sort_order) VALUES
 ('maths_bio','Maths and Biology',1),
 ('maths_cs','Maths and Computer Science',2),
 ('pure_sci_bio','Pure Science (Biology)',3),
 ('commerce','Commerce',4),
 ('arts','Arts',5),
 ('vocational','Vocational',6),
 ('other','Other',7);

-- Validates an eligibility list: known group codes, or the single token 'all'.
-- IMMUTABLE on purpose: the list is fixed by migration, so it may back CHECKs.
CREATE FUNCTION valid_group_codes(codes text[]) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT codes IS NULL
      OR codes = ARRAY['all']::text[]
      OR codes <@ ARRAY['maths_bio','maths_cs','pure_sci_bio','commerce','arts','vocational','other']::text[]
$$;

CREATE FUNCTION valid_area_codes(codes text[]) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT codes IS NULL
      OR codes <@ ARRAY['BLD','COD','SCI','HLT','PPL','CRT','BIZ','NUM','GOV','NAT']::text[]
$$;

-- Student stages in this build (stages 1-4; graduates are out of scope).
CREATE FUNCTION valid_stage_codes(codes text[]) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
  SELECT codes IS NULL
      OR codes <@ ARRAY['studying_12th','finished_12th','college_1_3','final_year']::text[]
$$;

-- ---------------------------------------------------------------------------
-- Non-secret runtime config (AppConfig in api/openapi.yaml). Exactly one row.
-- Hard limits and security settings come from code/env, not from here.
-- ---------------------------------------------------------------------------
CREATE TABLE app_config (
    singleton          boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    helpline_block_id  text,                                  -- approved distress_screen_text id
    updated_at         timestamptz NOT NULL DEFAULT now(),
    updated_by         uuid                                   -- FK added in 0002
);
INSERT INTO app_config (singleton) VALUES (true);
