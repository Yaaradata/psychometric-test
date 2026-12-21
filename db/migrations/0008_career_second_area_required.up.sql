-- 0008 careers: an approved career must have a second area (ADR-0004 update, YAA-52/YAA-53).
--
-- Every career now has a second area. The CSV loader rejects a blank one; this CHECK is the
-- database backstop, the same way 0007 backs up tie_priority.
--   * Drafts may leave second_area empty while being edited; the approval UPDATE
--     (draft -> approved) fails without it. Content is frozen after approval (kb_row_guard), so
--     a live row can never lose it.
--   * The existing CHECK (second_area IS DISTINCT FROM main_area) and the foreign key to
--     interest_area stay as they are.
--   * NOT VALID first, as in 0007: careers approved before this migration may have no second
--     area and cannot be edited. They must be replaced by new approved versions that carry one.
--     The CHECK applies to every new approval and is validated here when no such rows remain.

ALTER TABLE careers
    ADD CONSTRAINT careers_second_area_live
        CHECK (status <> 'approved' OR (second_area IS NOT NULL AND btrim(second_area) <> '')) NOT VALID;

DO $$
DECLARE
  missing integer;
BEGIN
  SELECT count(*) INTO missing FROM public.careers
   WHERE status = 'approved' AND (second_area IS NULL OR btrim(second_area) = '');
  IF missing = 0 THEN
    ALTER TABLE public.careers VALIDATE CONSTRAINT careers_second_area_live;
  ELSE
    RAISE WARNING 'careers: % live career(s) have no second_area. Approve new versions that carry one, then run: ALTER TABLE careers VALIDATE CONSTRAINT careers_second_area_live', missing;
  END IF;
END
$$;

COMMENT ON COLUMN careers.second_area IS
  'Second interest area. Required for approved careers (careers_second_area_live); drafts may leave it empty.';
