"""Response models for the report routes. Shapes equal `Report` in api/openapi.yaml
(tests/test_contract.py compares them). Served with `response_model_exclude_unset`, so a key the
builder did not set is absent and one it set to null stays null.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema

NullStr = Annotated[str | None, WithJsonSchema({"type": ["string", "null"]})]
OptList = Annotated[list[str] | None, WithJsonSchema({"type": "array"})]
OptBool = Annotated[bool | None, WithJsonSchema({"type": "boolean"})]
NullInt = Annotated[int | None, WithJsonSchema({"type": ["integer", "null"]})]


class ReportPart(BaseModel):
    title: str
    text: str


class ReportParts(BaseModel):
    part1: ReportPart
    part2: ReportPart
    part3: ReportPart | None = None
    part4: ReportPart
    semester_plan: ReportPart | None = None
    part5: ReportPart
    part6: ReportPart
    part7: ReportPart


class PathwayContainer(BaseModel):
    """tech-spec §5.3. Every element is a KB id or a fixed code."""

    model_config = ConfigDict(extra="allow")
    main_career_id: str
    alt_career_ids: list[str]
    steps: list[str]
    courses: list[str]
    exams: list[str]
    skills: list[str]
    internships: list[str]
    next_actions: list[str]
    idea_career_id: NullStr = None
    idea_fit: Annotated[
        Literal["strong", "partial", "low"] | None,
        WithJsonSchema({"enum": ["strong", "partial", "low", None]}),
    ] = None
    concerns: OptList = None
    worry_lines: OptList = None
    talk_it_over: OptList = None
    semester_plan: Annotated[list[dict[str, Any]] | None, WithJsonSchema({"type": "array"})] = None
    worth_exploring: OptList = None
    interests_wide: OptBool = None
    notes: OptList = None


class ExamLink(BaseModel):
    name: str
    url: str


class ResolvedStep(BaseModel):
    title: str
    text: str
    exam_dates: OptBool = None
    exam_links: list[ExamLink] = None  # type: ignore[assignment]  # unset = absent


class ResolvedPathway(BaseModel):
    career_id: str
    title: str
    area: str
    note: NullStr = None
    steps: list[ResolvedStep]


class Pathways(BaseModel):
    main: ResolvedPathway
    alternatives: list[ResolvedPathway]


class InterestScore(BaseModel):
    area: str
    name: str
    score: Annotated[int, Field(ge=0, le=100)]


class Ratings(BaseModel):
    clarity_before: NullInt = None
    clarity_after: NullInt = None
    sounds_like_you: NullInt = None


class Report(BaseModel):
    report_id: UUID
    source: Literal["ai", "template"]
    test_version: str
    parts: ReportParts
    container: PathwayContainer = None  # type: ignore[assignment]  # unset = absent
    pathways: Pathways = None  # type: ignore[assignment]
    interest_scores: list[InterestScore] = None  # type: ignore[assignment]
    questions: list[str]
    ratings: Ratings
    nudge: bool
    resume_code_hint: Annotated[str | None, WithJsonSchema({"type": "string"})] = None
    expires_at: datetime
