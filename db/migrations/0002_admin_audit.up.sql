-- 0002 admin users, admin sessions, append-only audit log (ADR-0008, ADR-0010, Q&A rev 4).

-- Team accounts: at most 5 active users, 4 roles. Username only; no phone, email or
-- other contact data is stored.
CREATE TABLE admin_user (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    username             text NOT NULL CHECK (username ~ '^[a-z0-9_.-]{3,40}$'),
    password_hash        text NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
    roles                text[] NOT NULL
                         CHECK (cardinality(roles) BETWEEN 1 AND 4
                                AND roles <@ ARRAY['editor','fact_checker','safety_reviewer','admin']::text[]),
    active               boolean NOT NULL DEFAULT true,
    password_changed_at  timestamptz NOT NULL DEFAULT now(),
    last_login_at        timestamptz,
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX admin_user_username_uq ON admin_user (lower(username));

-- Enforce "up to 5 admin users" (counting active accounts) under concurrency.
CREATE FUNCTION admin_user_limit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('admin_user_limit'));
  IF NEW.active AND (SELECT count(*) FROM public.admin_user WHERE active AND id <> NEW.id) >= 5 THEN
    RAISE EXCEPTION 'at most 5 active admin users are allowed'
      USING ERRCODE = 'check_violation';
  END IF;
  NEW.updated_at := now();
  RETURN NEW;
END
$$;
CREATE TRIGGER admin_user_limit BEFORE INSERT OR UPDATE ON admin_user
  FOR EACH ROW EXECUTE FUNCTION admin_user_limit();

ALTER TABLE app_config
  ADD CONSTRAINT app_config_updated_by_fk FOREIGN KEY (updated_by) REFERENCES admin_user(id);

-- Server-side admin sessions (ADR-0010): 30-min idle, 12-h absolute.
CREATE TABLE admin_session (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_user_id    uuid NOT NULL REFERENCES admin_user(id) ON DELETE CASCADE,
    token_hash       bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),  -- sha256
    csrf_token_hash  bytea NOT NULL CHECK (octet_length(csrf_token_hash) = 32),
    created_at       timestamptz NOT NULL DEFAULT now(),
    last_seen_at     timestamptz NOT NULL DEFAULT now(),
    expires_at       timestamptz NOT NULL,                                          -- absolute (12 h)
    revoked_at       timestamptz,
    CHECK (expires_at <= created_at + interval '12 hours')
);
CREATE INDEX admin_session_user_idx ON admin_session (admin_user_id);
CREATE INDEX admin_session_expires_idx ON admin_session (expires_at);

-- Append-only audit log. app_admin gets INSERT/SELECT only (0006); these triggers make
-- it append-only for every role, including the owner, short of dropping the trigger.
CREATE TABLE audit_log (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at               timestamptz NOT NULL DEFAULT now(),
    txid             bigint NOT NULL DEFAULT txid_current(),  -- ties a kb_approve row to its transaction (C10)
    actor_admin_id   uuid REFERENCES admin_user(id),          -- NULL for system jobs and unknown-user login failures
    actor            text NOT NULL,                           -- username or 'system'
    action           text NOT NULL CHECK (action IN (
                       'kb_approve','kb_reject','kb_import','kb_edit',
                       'user_create','user_update','config_update',
                       'login_failed','login_failed_lockout','purge_run')),
    target_table     text,
    target_id        text,
    target_version   integer,
    detail           jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(detail) = 'object'),
    CHECK (action <> 'kb_approve'
           OR (actor_admin_id IS NOT NULL AND target_table IS NOT NULL
               AND target_id IS NOT NULL AND target_version IS NOT NULL))
);
CREATE INDEX audit_log_at_idx ON audit_log (at);
CREATE INDEX audit_log_target_idx ON audit_log (target_table, target_id, target_version, action);

CREATE FUNCTION audit_log_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only (% refused)', TG_OP
    USING ERRCODE = 'insufficient_privilege';
END
$$;
CREATE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
-- at and txid are set by the server, never by the caller: a forged txid could otherwise
-- satisfy the C10 "audit row in this transaction" check (security review RC2).
CREATE FUNCTION audit_log_stamp() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.at   := now();
  NEW.txid := txid_current();
  RETURN NEW;
END
$$;
CREATE TRIGGER audit_log_stamp BEFORE INSERT ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_log_stamp();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only();
