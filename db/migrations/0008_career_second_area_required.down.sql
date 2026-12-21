-- 0008 down: drop the rule that an approved career needs a second area. No data is changed.

ALTER TABLE careers DROP CONSTRAINT careers_second_area_live;

COMMENT ON COLUMN careers.second_area IS NULL;
