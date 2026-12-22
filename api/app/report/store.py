"""Report persistence (role `app_student`: SELECT/INSERT on `pathway_result` and `report`).

`save` writes the final `pathway_result`, the `report` row, moves the session to REPORT and logs
`report_built`, in one transaction. A second build for the same session (a double tap, two tabs)
loses on the UNIQUE constraints and gets the stored report back, so there is one report and one AI
call per session (the `report_call_used` slot is also reserved once in the gateway).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.builder.core import BuildResult, canonical


@dataclass(frozen=True, slots=True)
class ReportInputs:
    profile: dict[str, Any]
    unknown_slots: list[str] = field(default_factory=list)
    student_questions: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class StoredReport:
    id: UUID
    source: str
    test_version: str
    parts: list[dict[str, Any]]  # [{key, title, text, ids_used}], every key of PARTS
    questions: list[str]
    nudge: bool
    container: dict[str, Any]
    profile: dict[str, Any]
    ratings: dict[str, int]


class ReportStore(Protocol):
    async def inputs(self, session_id: UUID) -> ReportInputs | None:
        """None until the conversation flow has stored the profile."""

    async def get(self, session_id: UUID) -> StoredReport | None: ...

    async def save(
        self,
        session_id: UUID,
        *,
        result: BuildResult,
        source: str,
        test_version: str,
        parts: list[dict[str, Any]],
        questions: list[str],
        nudge: bool,
    ) -> StoredReport:
        """Insert once. If the session already has a report, return that one unchanged."""


def _j(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class PgReportStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def inputs(self, session_id: UUID) -> ReportInputs | None:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT p.profile, s.conv_extra FROM profile p "
                        "JOIN session s ON s.id = p.session_id WHERE p.session_id = :id"
                    ),
                    {"id": session_id},
                )
            ).first()
        if row is None:
            return None
        extra = row.conv_extra or {}
        return ReportInputs(
            dict(row.profile),
            list(extra.get("unknown_slots") or []),
            list(extra.get("student_questions") or []),
        )

    async def get(self, session_id: UUID) -> StoredReport | None:
        async with self._engine.connect() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT r.id, r.source, r.test_version, r.parts, r.questions, r.nudge, "
                        "pr.container, COALESCE(p.profile, '{}'::jsonb) AS profile "
                        "FROM report r JOIN pathway_result pr ON pr.id = r.pathway_result_id "
                        "LEFT JOIN profile p ON p.session_id = r.session_id "
                        "WHERE r.session_id = :id"
                    ),
                    {"id": session_id},
                )
            ).first()
            if row is None:
                return None
            rated = await conn.execute(
                text("SELECT kind, value FROM rating WHERE session_id = :id"), {"id": session_id}
            )
            ratings = {r.kind: int(r.value) for r in rated}
        return StoredReport(
            row.id, row.source, row.test_version, list(row.parts), list(row.questions),
            row.nudge is not None, dict(row.container), dict(row.profile), ratings,
        )  # fmt: skip

    async def save(
        self,
        session_id: UUID,
        *,
        result: BuildResult,
        source: str,
        test_version: str,
        parts: list[dict[str, Any]],
        questions: list[str],
        nudge: bool,
    ) -> StoredReport:
        try:
            async with self._engine.begin() as conn:
                pid = (
                    await conn.execute(
                        text(
                            "INSERT INTO pathway_result (session_id, kind, container, input_hash, "
                            "output_hash, kb_version, rules_version) VALUES (:s, 'final', "
                            "CAST(:c AS jsonb), :ih, :oh, :kv, :rv) RETURNING id"
                        ),
                        {
                            "s": session_id,
                            "c": canonical(result.container).decode(),
                            "ih": result.input_hash,
                            "oh": result.output_hash,
                            "kv": result.kb_version,
                            "rv": result.rules_version,
                        },
                    )
                ).scalar_one()
                await conn.execute(
                    text(
                        "INSERT INTO report (session_id, pathway_result_id, source, test_version, "
                        "parts, questions, nudge) VALUES (:s, :p, :src, :tv, "
                        "CAST(:parts AS jsonb), CAST(:q AS jsonb), :n)"
                    ),
                    {
                        "s": session_id,
                        "p": pid,
                        "src": source,
                        "tv": test_version,
                        "parts": _j(parts),
                        "q": _j(questions),
                        "n": "1" if nudge else None,
                    },
                )
                await conn.execute(
                    text(
                        "WITH old AS (SELECT state FROM session WHERE id = :s FOR UPDATE), "
                        "up AS (UPDATE session SET state = 'REPORT', test_version = :tv, "
                        "report_call_used = report_call_used WHERE id = :s RETURNING id) "
                        "INSERT INTO session_event (session_id, kind, from_state, to_state) "
                        "SELECT :s, 'report_built', old.state, 'REPORT' FROM old, up"
                    ),
                    {"s": session_id, "tv": test_version},
                )
        except IntegrityError:  # lost the race: someone built it first
            existing = await self.get(session_id)
            if existing is None:
                raise
            return existing
        built = await self.get(session_id)
        assert built is not None
        return built


__all__ = ["PgReportStore", "ReportInputs", "ReportStore", "StoredReport"]
