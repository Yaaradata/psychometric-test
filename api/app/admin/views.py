"""Response models for the admin routes. Shapes must equal `KbRow`, `ImportReport` and the page
objects in api/openapi.yaml (tests/test_contract.py compares them).

`Null*` fields are required-or-optional per the contract and nullable: the contract says
`type: [string, 'null']`, which pydantic would otherwise serve as `anyOf`.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, WithJsonSchema

from app.admin.kb import KB_TABLES

NullStr = Annotated[str | None, WithJsonSchema({"type": ["string", "null"]})]
Table = Annotated[str, WithJsonSchema({"enum": list(KB_TABLES)})]
Status = Literal["draft", "approved", "rejected", "superseded"]
Release = Literal["R1", "R2"]
Moment = Annotated[datetime, WithJsonSchema({"type": "string", "format": "date-time"})]


class BlockingWarning(BaseModel):
    code: Literal["INSTRUCTION_LIKE_TEXT", "OFF_SOURCE_URL"]
    field: str


class RowValidation(BaseModel):
    ok: bool
    errors: list[str]
    warnings: list[str]
    blocking_warnings: list[BlockingWarning] = Field(default_factory=list)


class KbRow(BaseModel):
    table: Table
    id: str
    version: int
    status: Status
    release: Release
    data: dict[str, Any]
    ai_drafted: bool
    source_name: NullStr = None
    source_url: NullStr
    source_url_opened: bool = False
    checked_by: NullStr = None
    checked_on: Annotated[date | None, WithJsonSchema({"type": ["string", "null"]})] = None
    approved_by: NullStr = None
    approved_at: Annotated[datetime | None, WithJsonSchema({"type": ["string", "null"]})] = None
    rejected_reason: NullStr = None
    validation: RowValidation = Field(
        default_factory=lambda: RowValidation(ok=True, errors=[], warnings=[])
    )
    created_by: str
    created_at: Moment


class KbPage(BaseModel):
    items: list[KbRow]
    next_cursor: NullStr


class KbVersions(BaseModel):
    id: str
    versions: list[KbRow]


class Approved(BaseModel):
    row: KbRow
    kb_version: int


class ImportRow(BaseModel):
    line: int | None = None
    id: str | None = None
    result: Literal["created", "unchanged", "failed"] | None = None
    validation: RowValidation | None = None


class ImportReport(BaseModel):
    table: Table
    dry_run: bool
    created: int
    unchanged: int
    failed: int
    problems: Annotated[list[str] | None, WithJsonSchema({"type": "array"})] = None
    rows: Annotated[list[ImportRow], WithJsonSchema({"type": "array"})]


class AuditEntry(BaseModel):
    at: Moment
    actor: str
    action: str
    target: str
    detail: Annotated[dict[str, Any] | None, WithJsonSchema({"type": "object"})] = None


class AuditPage(BaseModel):
    items: list[AuditEntry]
    next_cursor: NullStr


# ---- ops: metrics, review logs, flagged sessions (YAA-85) ---------------------------------------

Stage = Annotated[
    str,
    WithJsonSchema({"enum": ["studying_12th", "finished_12th", "college_1_3", "final_year"]}),
]


OptInt = Annotated[int | None, WithJsonSchema({"type": "integer"})]
OptNum = Annotated[float | None, WithJsonSchema({"type": "number"})]
OptBool = Annotated[bool | None, WithJsonSchema({"type": "boolean"})]


class SecurityEventOut(BaseModel):
    kind: Literal["resume_bruteforce_suspected", "ai_breaker_open", "admin_lockout"]
    at: Moment
    count: OptInt = None


class AiHourOut(BaseModel):
    hour_start: Moment
    calls: int
    tokens: int
    skipped_by_breaker: int
    breaker_opened: int


class Metrics(BaseModel):
    """Every field is optional: a measure with no data yet is left out, never invented."""

    sessions_started: OptInt = None
    finish_rate: OptNum = None
    distress_stops: OptInt = None
    time_taken_median_s: OptNum = None
    time_taken_p80_s: OptNum = None
    sounds_like_you_mean: OptNum = None
    clarity_rise_mean: OptNum = None
    clarity_rise_share: OptNum = None
    ai_pass_rate: OptNum = None
    sessions_without_fallback_share: OptNum = None
    determinism_replay_ok_share: OptNum = None
    fallback_counts: Annotated[dict[str, int] | None, WithJsonSchema({"type": "object"})] = None
    template_reports: OptInt = None
    unmatched_ideas: OptInt = None
    missing_degrees: OptInt = None
    ai_calls_last_hour: OptInt = None
    ai_tokens_last_hour: OptInt = None
    ai_breaker_open: OptBool = None
    ai_enabled: OptBool = None
    ai_hourly: Annotated[list[AiHourOut] | None, WithJsonSchema({"type": "array"})] = None
    security_events: Annotated[list[SecurityEventOut] | None, WithJsonSchema({"type": "array"})] = (
        None
    )


class ReviewLogItem(BaseModel):
    masked_text: str
    stage: Stage | None = None
    group: NullStr = None
    degree: NullStr = None
    created_at: Moment


class ReviewLogPage(BaseModel):
    items: list[ReviewLogItem]
    next_cursor: NullStr


class FlaggedItem(BaseModel):
    flag_id: UUID
    level: Literal["stress", "self_harm"]
    source: Literal["word_list", "ai", "both"]
    masked_excerpt: str
    stage: Stage | None = None
    reviewed: bool | None = None
    created_on: date


class FlaggedPage(BaseModel):
    items: list[FlaggedItem]
    next_cursor: NullStr
