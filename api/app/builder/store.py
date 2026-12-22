"""Run the builder with a trace span and save the result in `pathway_result` (role app_student:
SELECT/INSERT). The I/O lives here so that `build` stays pure. The span carries hashes, versions
and the chosen career IDs only: no profile field and no free text."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from opentelemetry import trace
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.builder.core import BuildResult, build, canonical
from app.builder.kb import KbView, SnapshotLike
from app.builder.rules import DEFAULT_RULES, RulesConfig

tracer = trace.get_tracer("app.builder")

KINDS = ("preliminary", "final")


def traced_build(
    profile: Mapping[str, Any],
    kb_snapshot: SnapshotLike | KbView,
    rules_config: RulesConfig = DEFAULT_RULES,
    release: str = "R1",
) -> BuildResult:
    with tracer.start_as_current_span("builder.build") as span:
        res = build(profile, kb_snapshot, rules_config, release)
        span.set_attribute("builder.release", release)
        span.set_attribute("builder.kb_version", res.kb_version)
        span.set_attribute("builder.rules_version", res.rules_version)
        span.set_attribute("builder.input_hash", res.input_hash)
        span.set_attribute("builder.output_hash", res.output_hash)
        span.set_attribute("builder.main_career_id", str(res.container["main_career_id"]))
        span.set_attribute("builder.main_rule", str(res.container["main_rule"]))
        return res


async def save_pathway_result(
    engine: AsyncEngine, session_id: UUID, kind: str, res: BuildResult
) -> UUID:
    """Insert one `pathway_result` row (container, both hashes, kb and rules versions)."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    with tracer.start_as_current_span("builder.save") as span:
        span.set_attribute("builder.kind", kind)
        async with engine.begin() as conn:
            row = await conn.execute(
                text(
                    "INSERT INTO pathway_result (session_id, kind, container, input_hash, "
                    "output_hash, kb_version, rules_version) "
                    "VALUES (:s, :k, CAST(:c AS jsonb), :ih, :oh, :kv, :rv) RETURNING id"
                ),
                {
                    "s": session_id,
                    "k": kind,
                    "c": canonical(res.container).decode(),
                    "ih": res.input_hash,
                    "oh": res.output_hash,
                    "kv": res.kb_version,
                    "rv": res.rules_version,
                },
            )
            rid: UUID = row.scalar_one()
            return rid
