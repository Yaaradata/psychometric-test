# ADR-0002: LLM provider and models

Status: Accepted · 18 Dec 2026

## Context
The approved Q&A (TO-1, B-4) chose OpenRouter, with at most 20 conversation calls + 1 report call per student, only providers that don't train on prompts, and no spend cap. The conversation needs low latency (p95 < 4 s, hard 8 s). The report needs quality (30 s). Exact models aren't fixed yet; the brief recommends comparing candidates on 50 test profiles.

## Decision
- **Provider:** OpenRouter Chat Completions API, key `OPENROUTER_API_KEY`.
- **Two tiers, pinned by env:** `OPENROUTER_MODEL_CONVERSATION` (fast tier, for the `word` and `understand` jobs) and `OPENROUTER_MODEL_REPORT` (stronger tier, for the `report` job). Values are exact versioned model slugs, never `latest`-style aliases. Every `ai_call` row records the model slug actually returned.
- **Selection:** the AI & Integration Engineer runs the 50 test profiles through 2–3 candidates per tier (a small model class for the conversation, a larger model class for the report). They pick on schema pass rate (≥ 98%), p95 latency, guardrail failures and cost, and record the result in an addendum to this ADR before R1. A candidate must support strict `json_schema` structured outputs.
- **Data controls in every request:** `provider.data_collection = "deny"` (excludes providers that store or train on prompts), `provider.only = OPENROUTER_PROVIDER_ALLOWLIST` (comma-separated provider slugs vetted for no training), `provider.require_parameters = true` (route only to providers honouring `response_format`), and `provider.allow_fallbacks = true` **within** the allow-list. Turn on OpenRouter's account-level setting to disable prompt logging and training on the account as a second control.
- **Output:** `response_format = {type: "json_schema", json_schema: {name, strict: true, schema}}` with the schemas in `prompts/<job>/v*/schema.json`.
- **Not sent:** session ID, resume code, IP, cookies, or any unmasked text. OpenRouter's `user` field is **not** set.

## Consequences
- **+** Models are swapped by config. The allow-list and `data_collection: deny` enforce the no-training rule per request.
- **−** Data is processed outside India; this is allowed for the prototype (DP-4) and must be re-checked before the pilot (X-3).
- **−** No spend cap at the account level (B-4). Cost is bounded only by the per-session cap and session-creation rate limits (threat model).

## Alternatives
- Direct provider APIs (Anthropic, OpenAI, Google): stronger contractual terms, but a model switch means code changes; this can be revisited for the pilot.
- A self-hosted or India-hosted model: meets residency, but adds ops and quality risk for a prototype.
- One model for everything: simpler, but either slow for the conversation or weak for the report.
