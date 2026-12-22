UPDATE session SET mode_reason = 'cap' WHERE mode_reason = 'clock';
ALTER TABLE session DROP CONSTRAINT session_mode_reason_check;
ALTER TABLE session ADD CONSTRAINT session_mode_reason_check
    CHECK (mode_reason IN ('cap','breaker','ai_disabled','ai_failures','off_topic'));
ALTER TABLE session DROP COLUMN conv_extra;
