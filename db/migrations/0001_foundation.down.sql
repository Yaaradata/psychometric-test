DROP TABLE IF EXISTS app_config;
DROP FUNCTION IF EXISTS valid_stage_codes(text[]);
DROP FUNCTION IF EXISTS valid_area_codes(text[]);
DROP FUNCTION IF EXISTS valid_group_codes(text[]);
DROP TABLE IF EXISTS twelfth_group;
DROP TABLE IF EXISTS interest_area;

REVOKE USAGE ON SCHEMA public FROM app_student, app_admin;

-- Roles are cluster-wide. Drop them only if nothing else in the cluster still
-- depends on them (e.g. another database on the same throwaway server).
DO $$
BEGIN
  BEGIN
    DROP ROLE IF EXISTS app_student;
  EXCEPTION WHEN dependent_objects_still_exist THEN
    RAISE NOTICE 'app_student kept: still referenced elsewhere in the cluster';
  END;
  BEGIN
    DROP ROLE IF EXISTS app_admin;
  EXCEPTION WHEN dependent_objects_still_exist THEN
    RAISE NOTICE 'app_admin kept: still referenced elsewhere in the cluster';
  END;
END
$$;
-- Extensions are left installed (harmless, and other objects may use them).
