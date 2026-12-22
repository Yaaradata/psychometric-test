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
- **Provider check on every response** (threat model I8, C6): the provider that served the call is stored in `ai_call.provider_used`. A response from a provider that is missing or not in `OPENROUTER_PROVIDER_ALLOWLIST` is discarded unread and treated as a failed attempt (`status = rejected_provider`, normal retry/fallback).
- **Circuit breaker, not a spend cap** (threat model D5, C6): `AI_GLOBAL_HOURLY_CALL_LIMIT` (default 2,000 gateway attempts per hour across all sessions, counted in Postgres, ADR-0010). Above it the gateway refuses new calls; sessions go `tap_only` and reports use the template, so students still finish (AC-63). `AI_ENABLED=false` is a kill switch with the same effect. Both are checked before the per-session budget (ADR-0005). The admin dashboard shows AI calls/tokens per hour and the breaker state.
- **Key:** a dedicated OpenRouter key for this product only, so it can be revoked alone. It lives only in the `api` container env, never in `web` or any `NEXT_PUBLIC_*` variable.

## Consequences
- **+** Models are swapped by config. The allow-list and `data_collection: deny` enforce the no-training rule per request, and the provider check makes a routing mistake visible and harmless.
- **+** Worst-case AI spend is bounded to about `AI_GLOBAL_HOURLY_CALL_LIMIT` calls per hour without blocking the service.
- **−** Data is processed outside India; this is allowed for the prototype (DP-4) and must be re-checked before the pilot (X-3).
- **−** No spend cap at the account level (B-4). Cost is bounded by the per-session cap, session-creation rate limits and the hourly breaker (threat model §5.11). A per-key credit limit before the pilot is a BA Q&A item.
- **−** When the breaker opens, everyone gets tap-only for the rest of the hour.

Amended 22 Dec 2026 (YAA-197): a direct Claude API transport is available behind `AI_PROVIDER=anthropic`; see ADR-0014. OpenRouter stays the default.

Amended 18 Dec 2026 (YAA-34): provider check, circuit breaker and kill switch from threat model C6.

## Alternatives
- Direct provider APIs (Anthropic, OpenAI, Google): stronger contractual terms, but a model switch means code changes; this can be revisited for the pilot.
- A self-hosted or India-hosted model: meets residency, but adds ops and quality risk for a prototype.
- One model for everything: simpler, but either slow for the conversation or weak for the report.
