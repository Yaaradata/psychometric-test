"""Tracer interface with a no-op default (ADR-0007), and OpenTelemetry with no exporter.

There is no Langfuse in this build. The gateway calls the tracer only **after** the input check,
so a future adapter only ever sees masked documents. `session_ref` is the session's random
`trace_ref`, never the session id or the resume code.

OpenTelemetry: the gateway opens one `ai.attempt` span per attempt with job, attempt, status,
HTTP status and latency (no prompt or output text). `configure_otel()` installs an SDK tracer
provider with no span processor while `OTEL_TRACES_EXPORTER=none`, so spans are created and
dropped in-process; a collector can be added by env in the cloud phase.
"""

from __future__ import annotations

from typing import Any, Protocol

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider


class Tracer(Protocol):
    def start_session_trace(self, session_ref: str) -> None: ...

    def span(self, job: str, attrs: dict[str, Any]) -> object: ...

    def end(self, ctx: object, output: Any, status: str) -> None: ...


class NoopTracer:
    def start_session_trace(self, session_ref: str) -> None:
        return None

    def span(self, job: str, attrs: dict[str, Any]) -> object:
        return None

    def end(self, ctx: object, output: Any, status: str) -> None:
        return None


_configured = False


def configure_otel(exporter: str) -> None:
    """Install the SDK provider once. Only `none` is supported in this build."""
    global _configured
    if _configured:
        return
    if exporter != "none":
        raise ValueError("OTEL_TRACES_EXPORTER: only 'none' is supported in this build (ADR-0007)")
    trace.set_tracer_provider(TracerProvider())
    _configured = True
