"""Nightly determinism replay (ADR-0004, tech spec §10.3).

Rebuild the pathway of stored final results from the stored profile and the KB snapshot they were
built on, and compare the new `output_hash` with the stored one. The result goes to
`determinism_replay`, which `v_metric_determinism` reads (target: 100% identical).

Inputs come from `determinism_replay_inputs()` (migration 0014): profile, versions and the stored
hash, with no session id. Only counts and hashes are logged; no profile field ever is.

Scope (R1): the function returns only results that were never replayed, so this checks the
run-to-run determinism of NEW results. It does not re-check old results after a deploy that
changes the builder's output; that is accepted for R1. Results it cannot rebuild (`errors`) or that
were built under other rules (`skipped_rules_version`) are not written, so they come back every
night; their counts are logged as a warning below so an operator can see them.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Protocol

from opentelemetry import trace
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.builder.core import BuildError, build
from app.builder.rules import DEFAULT_RULES, RulesConfig
from app.kb.read.service import SnapshotNotFound

log = logging.getLogger("app.jobs.replay")
tracer = trace.get_tracer("app.jobs")

DEFAULT_BATCH = 200


class SnapshotReader(Protocol):
    async def at(self, version: int) -> Any: ...


@dataclass(frozen=True, slots=True)
class ReplayResult:
    replayed: int
    identical: int
    mismatched: int
    skipped_rules_version: int
    errors: int


async def run_replay(
    engine: AsyncEngine,
    kb: SnapshotReader,
    now: datetime,
    *,
    release: str,
    rules: RulesConfig = DEFAULT_RULES,
    batch: int = DEFAULT_BATCH,
) -> ReplayResult:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    identical = mismatched = skipped = errors = 0
    with tracer.start_as_current_span("jobs.replay") as span:
        async with engine.connect() as conn:
            rows = (
                (
                    await conn.execute(
                        text("SELECT * FROM determinism_replay_inputs(:n)"), {"n": batch}
                    )
                )
                .mappings()
                .all()
            )
        for row in rows:
            if row["rules_version"] != rules.version:
                skipped += 1  # built under other rules: not replayable by this code
                continue
            try:
                snap = await kb.at(int(row["kb_version"]))
                replay_hash = build(row["profile"], snap, rules, release).output_hash
            except (BuildError, SnapshotNotFound, KeyError, TypeError, ValueError):
                errors += 1
                continue
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO determinism_replay "
                        "(pathway_result_id, replayed_at, replay_output_hash) VALUES (:p, :t, :h)"
                    ),
                    {"p": row["pathway_result_id"], "t": now, "h": replay_hash},
                )
            if replay_hash == row["output_hash"]:
                identical += 1
            else:
                mismatched += 1
        result = ReplayResult(
            replayed=identical + mismatched,
            identical=identical,
            mismatched=mismatched,
            skipped_rules_version=skipped,
            errors=errors,
        )
        for name, value in asdict(result).items():
            span.set_attribute(f"replay.{name}", value)
    if mismatched or errors or skipped:
        log.warning("determinism replay needs attention: %s", asdict(result))
    else:
        log.info("determinism replay: %s", asdict(result))
    return result
