# Prompts (ai-call-design §8)

One folder per AI job and version: `prompts/<job>/v<major>.<minor>/system.md` and `schema.json`.

- The API loads every prompt listed in `api/app/ai/prompts.py` (`PROMPT_JOBS`) once at startup and
  computes `prompt_sha` (sha256 of the system text + canonical schema JSON). The sha goes on every
  `ai_call` row. A missing or broken prompt stops startup.
- In the image this folder is copied to `/srv/prompts` (`deploy/api.Dockerfile`). Locally and in
  tests, `PROMPTS_DIR` points at this folder.
- A job PR adds its folder here **and** its line in `PROMPT_JOBS`; `api/tests/gateway/test_prompts.py`
  checks that the two match.
- Changing a prompt means a new version folder; the old one stays so old `ai_call` rows can be read.
