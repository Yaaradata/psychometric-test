# Architecture Decision Records

Format: Context · Decision · Consequences · Alternatives. Status values: Proposed, Accepted, Superseded. Changing an accepted ADR after the build starts needs a new ADR and CTO approval.

| # | Title | Status |
|---|---|---|
| [0001](0001-stack-and-repo-layout.md) | Stack and repo layout: Next.js + FastAPI + PostgreSQL 16, one modular API, local Docker Compose | Accepted |
| [0002](0002-llm-provider-and-models.md) | LLM provider and models: OpenRouter, two pinned tiers, no-training providers only | Accepted |
| [0003](0003-code-drives-ai-talks.md) | Code drives, AI talks: a deterministic conversation controller | Accepted |
| [0004](0004-deterministic-pathway-builder.md) | Deterministic pathway builder as a pure function | Accepted |
| [0005](0005-ai-failure-policy-and-tap-only-fallback.md) | AI failure policy: timeouts, one retry, budget 20 + 1, tap-only and template fallbacks | Accepted |
| [0006](0006-anonymous-session-and-resume-code.md) | Anonymous session token and resume code without personal data | Accepted |
| [0007](0007-observability-without-langfuse.md) | Observability without Langfuse: `ai_call` table + tracer interface (replaces the planned Langfuse ADR) | Accepted |
| [0008](0008-kb-versioning-and-single-approval.md) | KB row versioning, single fact-checker approval, approved-only reads | Accepted |
| [0009](0009-masking-before-ai-log-store.md) | Mandatory masking before every AI call, log and store | Accepted |
| [0010](0010-rate-limiting-in-postgres.md) | Rate limiting and admin auth on PostgreSQL (no Redis) | Accepted |
| [0011](0011-career-idea-matching.md) | Career idea matching: aliases + trigram first, AI suggestions checked by code | Accepted |
| [0012](0012-offline-queue-idempotent-answers.md) | Offline answer queue with idempotent `client_seq` writes | Accepted |
