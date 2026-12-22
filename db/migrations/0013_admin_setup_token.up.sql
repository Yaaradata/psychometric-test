-- 0013 one-time setup tokens and display names for admin users (YAA-180, ADR-0010).
-- createAdminUser stores the new account with a random password nobody knows, plus a setup token
-- the new user trades for their own password (POST /api/admin/password). Only sha256(token) is
-- kept; the row is deleted when it is used and a user has at most one open token.
CREATE TABLE admin_setup_token (
    admin_user_id  uuid PRIMARY KEY REFERENCES admin_user(id) ON DELETE CASCADE,
    token_hash     bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
    created_at     timestamptz NOT NULL DEFAULT now(),
    expires_at     timestamptz NOT NULL
);
GRANT SELECT, INSERT, UPDATE, DELETE ON admin_setup_token TO app_admin;

ALTER TABLE admin_user ADD COLUMN display_name text CHECK (char_length(display_name) <= 64);
