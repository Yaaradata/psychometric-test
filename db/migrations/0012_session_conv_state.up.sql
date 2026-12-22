-- 0012 conversation state the session columns cannot hold (YAA-176).
-- `conv_extra` keeps the controller's small non-column state (current wording, conversation clock,
-- per-slot tap-only / asked flags, masked student questions). Masked text only (ADR-0009); no raw
-- student text ever lands here. `mode_reason` gains 'clock' for the 6:00 switch to tap-only (FR-15).
ALTER TABLE session ADD COLUMN conv_extra jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(conv_extra) = 'object');
ALTER TABLE session DROP CONSTRAINT session_mode_reason_check;
ALTER TABLE session ADD CONSTRAINT session_mode_reason_check
    CHECK (mode_reason IN ('cap','breaker','ai_disabled','ai_failures','off_topic','clock'));
