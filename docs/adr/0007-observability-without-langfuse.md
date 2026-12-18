# ADR-0007: Observability without Langfuse (replaces the planned Langfuse ADR)

Status: Accepted · 18 Dec 2026

## Context
The original task asked for a Langfuse ADR and Langfuse trace fields. The approved Q&A (DP-6, TO-1) removed Langfuse from this build and asked that it can be added later with masked prompts. There are no third-party trackers (DP-7). The success measures (MS-1…MS-5) must still be computable.

## Decision
- **System of record:** the `ai_call` table (one row per HTTP attempt) and the `session_event` table, with SQL views `v_metric_*` for every measure in tech spec §10.3, exposed through `GET /api/admin/metrics`.
- **`Tracer` interface** in `api/app/ai/tracing.py`: `start_session_trace(session_ref)`, `span(job, attrs) -> ctx`, `end(ctx, output, status)`. The default `NoopTracer` is used now. The gateway calls the tracer **after** masking, so any future adapter (Langfuse) only ever sees masked prompts. `session_ref` is a per-session random trace ID, never the session ID or code.
- **OpenTelemetry** auto-instrumentation for FastAPI and httpx with `OTEL_TRACES_EXPORTER=none` by default. A local collector or Grafana stack can be enabled by env in the cloud phase.
- **Reserved env names:** `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` (unused).
- **Retention:** masked `ai_call.input_masked` is purged after 30 days (a nightly job); metadata is kept.

## Consequences
- **+** No new service to run locally and no data leaves the laptop except to OpenRouter. Langfuse becomes an adapter + env change.
- **−** No trace UI. Debugging uses SQL on `ai_call`; DevOps provides saved queries (YAA-29).
- YAA-29 and YAA-30 descriptions still mention Langfuse; they should follow this ADR (flagged in the YAA-24 summary).

## Alternatives
- Langfuse now (self-hosted): rejected by the approved Q&A.
- OpenRouter Broadcast: sends data to another third party, so rejected.
