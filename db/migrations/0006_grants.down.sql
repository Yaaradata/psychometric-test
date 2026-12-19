REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_student, app_admin;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM app_student, app_admin;
GRANT EXECUTE ON FUNCTION kb_register(text) TO PUBLIC;
