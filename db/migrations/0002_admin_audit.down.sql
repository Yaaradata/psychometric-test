DROP TABLE IF EXISTS audit_log;
DROP FUNCTION IF EXISTS audit_log_append_only();
DROP FUNCTION IF EXISTS audit_log_stamp();
DROP TABLE IF EXISTS admin_session;
ALTER TABLE app_config DROP CONSTRAINT IF EXISTS app_config_updated_by_fk;
DROP TABLE IF EXISTS admin_user;
DROP FUNCTION IF EXISTS admin_user_limit();
