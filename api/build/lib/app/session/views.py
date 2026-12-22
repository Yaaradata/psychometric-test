"""Response models for the session routes. Shapes must equal `SessionView`, `SessionCreated`
and `Error` in api/openapi.yaml (tests/test_contract.py compares them).

`Opt*` aliases are "may be absent" fields that the contract documents as a plain type, so the
served schema stays `type: string` and not `anyOf [string, null]`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, WithJsonSchema

OptStr = Annotated[str | None, WithJsonSchema({"type": "string"})]
OptInt = Annotated[int | None, WithJsonSchema({"type": "integer"})]
OptBool = Annotated[bool | None, WithJsonSchema({"type": "boolean"})]
OptDict = Annotated[dict[str, Any] | None, WithJsonSchema({"type": "object"})]

State = Literal[
    "NEW", "STAGE", "CLARITY_BEFORE", "CONVERSATION", "CONFIRMATION", "QUIZ", "TIE_BREAK",
    "REALITY_CHECK", "BUILDING", "REPORT", "DONE", "PAUSED_DISTRESS", "EXPIRED",
]  # fmt: skip
_StepKindLit = Literal[
    "welcome_back", "question", "clarifier", "clarity", "confirmation", "quiz_item",
    "tie_breaker", "reality_check", "building", "report", "distress", "expired",
]  # fmt: skip
StepKind = Annotated[_StepKindLit, WithJsonSchema({"enum": list(get_args(_StepKindLit))})]


class Option(BaseModel):
    value: str
    label: str


class BotMessage(BaseModel):
    kind: Literal["reply", "kb_answer", "kind_line", "notice", "clarifier_intro"]
    text: str
    source: Annotated[
        Literal["ai", "standard", "kb"] | None, WithJsonSchema({"enum": ["ai", "standard", "kb"]})
    ] = None


class SummaryItem(BaseModel):
    slot: str
    label: str
    value_label: str
    editable: bool
    highlighted: OptBool = None
    group: Annotated[
        Literal["about_you", "your_idea", "your_plans"] | None,
        WithJsonSchema({"enum": ["about_you", "your_idea", "your_plans"]}),
    ] = None
    chips: Annotated[list[str] | None, WithJsonSchema({"type": "array"})] = None
    values: Annotated[list[str] | None, WithJsonSchema({"type": "array"})] = None
    multi: OptBool = None
    max_select: OptInt = None
    options: Annotated[list[Option] | None, WithJsonSchema({"type": "array"})] = None


_OptionList = Annotated[list[Option] | None, WithJsonSchema({"type": "array"})]


class Distress(BaseModel):
    level: Annotated[
        Literal["stress", "self_harm"] | None, WithJsonSchema({"enum": ["stress", "self_harm"]})
    ] = None
    message: OptStr = None
    helpline_block: OptStr = None
    choices: Annotated[list[str] | None, WithJsonSchema({"type": "array"})] = None


_DISTRESS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "level": {"enum": ["stress", "self_harm"]},
        "message": {"type": "string"},
        "helpline_block": {"type": "string"},
        "choices": {"type": "array"},
    },
    "required": [],
}


class Step(BaseModel):
    kind: StepKind
    slot: OptStr = None
    text: OptStr = None
    wording_source: Annotated[
        Literal["ai", "standard"] | None, WithJsonSchema({"enum": ["ai", "standard"]})
    ] = None
    options: _OptionList = None
    multi: OptBool = None
    max_select: OptInt = None
    allow_text: OptBool = None
    allow_skip: OptBool = None
    attempt: OptInt = None
    summary: Annotated[list[SummaryItem] | None, WithJsonSchema({"type": "array"})] = None
    idea_choices: _OptionList = None
    item_id: OptStr = None
    career_id: OptStr = None
    career_title: OptStr = None
    step_no: OptInt = None
    step_total: OptInt = None
    distress: Annotated[Distress | None, WithJsonSchema(_DISTRESS_SCHEMA)] = None
    report_ready: OptBool = None


class Progress(BaseModel):
    questions_used: int
    max_questions: Literal[12]
    quiz_done: OptInt = None
    quiz_total: OptInt = None


class SessionView(BaseModel):
    state: State
    mode: Literal["ai", "tap_only"]
    release: Annotated[Literal["R1", "R2"] | None, WithJsonSchema({"enum": ["R1", "R2"]})] = None
    messages: Annotated[list[BotMessage] | None, WithJsonSchema({"type": "array"})] = None
    step: Step
    progress: Progress
    last_seq: OptInt = None
    replayed: OptBool = None
    expires_at: datetime


class SessionCreated(BaseModel):
    resume_code: str
    expires_at: datetime
    view: SessionView


class ErrorBody(BaseModel):
    code: Literal[
        "UNAUTHENTICATED", "FORBIDDEN", "NOT_FOUND", "INVALID_CODE", "SESSION_EXPIRED",
        "RESUME_LOCKED", "RATE_LIMITED", "STATE_CONFLICT", "SEQ_GAP", "ALREADY_DECIDED",
        "SESSION_PAUSED", "VALIDATION_ERROR", "TEXT_TOO_LONG", "PAYLOAD_TOO_LARGE",
        "ORIGIN_REJECTED", "SELF_APPROVAL", "WARNINGS_NOT_CLEARED", "INTERNAL",
    ]  # fmt: skip
    message: str
    details: OptDict = None
    request_id: OptStr = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody
