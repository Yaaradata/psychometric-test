# Prompt changelog

One entry per prompt version. Changing a prompt means a new version folder (see README.md).

## understand 1.0 (YAA-72, YAA-175)
- First version: `system.md`, `schema.json`.
- `examples.jsonl` (YAA-175): three worked input/output pairs taken from the job's test fixtures.
  They are documentation and eval seeds only; the system prompt does not embed them.
- Code, not the prompt, enforces the student-question reply rules (grounded in the snippets passed
  in, at most 2 sentences / 45 words, no markup or Tamil script). A reply that breaks them is
  retried once, then shown as "I don't have that information yet." (YAA-175).

## word 1.0 (YAA-71)
- First version.

## report 1.0 (YAA-73)

- First version.
- No word limits for the AI report (product decision, 22 Dec 2026). `ids_by_part` in the input lists
  the exact IDs each part may use.
- Name every phrase the report check bans ("you cannot" and the KB list), and ask for "what you
  can do" wording. On the owner's laptop both Claude replies for a doctor idea were rejected only
  for "you cannot" in part3 (22 Dec 2026).
