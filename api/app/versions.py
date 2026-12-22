"""Version tags reported by /api/health. Placeholders until the KB, prompts and quiz land."""

from app.builder.rules import DEFAULT_RULES

KB_VERSION = 0
RULES_VERSION = DEFAULT_RULES.version  # the pathway builder's rules (YAA-64)
PROMPTS_VERSION = "0"
QUIZ_VERSION = 1
