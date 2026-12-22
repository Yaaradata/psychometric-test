# ADR-0014: Direct Claude API option next to OpenRouter

Status: Accepted · 22 Dec 2026 (YAA-197)

## Context
ADR-0002 chose OpenRouter. The owner wants the option to call the Claude API (Anthropic Messages API) directly, with an Anthropic key, without changing any safety control.

## Decision
- `AI_PROVIDER=openrouter|anthropic`, default `openrouter`, so existing setups change nothing. If a provider has no key but the other one does, the startup log warns; the log always names the provider in use.
- A second transport, `AnthropicTransport`, sits behind the same `AiGateway`. It translates the gateway's request body to a Messages API call and the reply back, so timeouts, retry/fallback, per-session cap, `AI_GLOBAL_HOURLY_CALL_LIMIT`, `AI_ENABLED`, schema validation, `tap_only` and the report template fallback are shared code.
- Keys and models: `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL_CONVERSATION`, `ANTHROPIC_MODEL_REPORT`. Exact versioned names; names ending `-latest` are refused at startup.
- Provider check: direct calls are served by provider `anthropic`, which must be in the allow-list. `AI_PROVIDER_ALLOWLIST` is the new name; when empty, `OPENROUTER_PROVIDER_ALLOWLIST` is used (backward compatible).
- Structured output: the Messages API gets the job's JSON Schema in the system text and the reply is validated by the gateway's Pydantic models and job checks, like any other reply. No prefill, no provider-specific schema features.
- `ai_call`: `model_used` from the reply, `provider_used = anthropic`, tokens from `usage`, `cost_usd` null (not returned).
- Logging: nothing new. The key and the prompts are never logged.

## Consequences
- **+** Direct contract with Anthropic; fewer hops. OpenRouter remains the default and its `data_collection: deny` routing is untouched.
- **−** No OpenRouter routing controls (`data_collection`, `only`) apply; the data terms are Anthropic's API terms. Re-check against X-3 before the pilot.
- **−** `OPENROUTER_API_KEY` is no longer needed when `AI_PROVIDER=anthropic`, but the variable must still exist (empty is fine; compose always sets it).
- **−** No cost figure per call with direct calls.
