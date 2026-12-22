"""What the AI jobs see of the gateway (ai-call-design §2-4, §9; ADR-0005).

A job builds an `AiRequest` (its prompt from the startup registry, the masked input document, its
Pydantic output model and its job checks) and calls `gateway.run(req)`. The gateway does the rest:
kill switch, hourly breaker, per-session budget, timeouts, one retry after 3 s, provider check,
schema check, the job checks, one `ai_call` row per attempt, and the tap-only switch. It never
raises for a model or network problem: the caller gets an `AiOutcome` with `ok=False` and the
fallback to use.

Why the job checks run inside the gateway: `app_student` may only INSERT into `ai_call` (0006
grants), so a row cannot be corrected after it is written. The gateway writes each row once, after
the job's checks, with the final status, `validation_errors` and `fallback`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Protocol
from uuid import UUID

from pydantic import BaseModel

from app.ai.prompts import Prompt

# Jobs (ai_call.job) and tiers (ADR-0002).
WORD: Final = "word"
UNDERSTAND: Final = "understand"
REPORT: Final = "report"
JOBS: Final = frozenset({WORD, UNDERSTAND, REPORT})
CONVERSATION_JOBS: Final = frozenset({WORD, UNDERSTAND})

# ai_call.status (§9).
OK: Final = "ok"
TIMEOUT: Final = "timeout"
ERROR: Final = "error"
INVALID: Final = "invalid"
REJECTED_PROVIDER: Final = "rejected_provider"
SKIPPED_BUDGET: Final = "skipped_budget"
SKIPPED_BREAKER: Final = "skipped_breaker"
SKIPPED_DISABLED: Final = "skipped_disabled"
SKIPPED: Final = frozenset({SKIPPED_BUDGET, SKIPPED_BREAKER, SKIPPED_DISABLED})

# ai_call.fallback (§9).
FALLBACK_NONE: Final = "none"
FALLBACK_STANDARD: Final = "standard_wording"
FALLBACK_UNCLEAR: Final = "unclear"
FALLBACK_TAP_ONLY: Final = "tap_only"
FALLBACK_TEMPLATE: Final = "template"
FALLBACK_I_DONT_KNOW: Final = "i_dont_know"
FALLBACKS: Final = frozenset(
    {
        FALLBACK_NONE,
        FALLBACK_STANDARD,
        FALLBACK_UNCLEAR,
        FALLBACK_TAP_ONLY,
        FALLBACK_TEMPLATE,
        FALLBACK_I_DONT_KNOW,
    }
)
DEFAULT_FALLBACK: Final[Mapping[str, str]] = {
    WORD: FALLBACK_TAP_ONLY,
    UNDERSTAND: FALLBACK_TAP_ONLY,
    REPORT: FALLBACK_TEMPLATE,
}

# session.mode_reason values the gateway sets (0004).
TAP_CAP: Final = "cap"
TAP_BREAKER: Final = "breaker"
TAP_AI_DISABLED: Final = "ai_disabled"
TAP_AI_FAILURES: Final = "ai_failures"

Validator = Callable[[dict[str, Any]], Sequence[str]]
"""Job checks (§5-7) on the schema-valid output. Returns error codes; empty = pass. Must not
raise; if it does, the gateway records `job_check_crashed` and treats the reply as invalid."""


@dataclass(frozen=True, slots=True)
class AiRequest:
    job: str
    session_id: UUID
    prompt: Prompt
    user: Mapping[str, Any]
    """The JSON input document. Free text only as `MaskedText` under `student_text`,
    `student_questions` or a student turn's `text`. No session id, code, IP or token."""
    slot: str | None = None
    output_model: type[BaseModel] | None = None
    validate: Validator | None = None
    fallback: str | None = None
    """What the caller shows if this call fails (recorded on the last row). Defaults: word and
    understand → tap_only, report → template."""

    check_fallback: str | None = None
    """If set, a final failure caused by the job's own checks (the reply was valid JSON and
    schema-valid but broke a rule) records this fallback and does NOT switch the session to
    tap_only. Other failures (timeout, network, schema) still use `fallback` and tap_only."""

    def fallback_value(self) -> str:
        return self.fallback or DEFAULT_FALLBACK[self.job]

    def soft_check_failure(self, status: str, error_code: str | None, errs: Sequence[str]) -> bool:
        """A job-check failure that is not a schema or crash failure (those stay tap_only)."""
        return (
            self.check_fallback is not None
            and status == INVALID
            and error_code == "job_check"
            and bool(errs)
            and not any(e.startswith("schema:") or e == "job_check_crashed" for e in errs)
        )

    def fallback_for(self, status: str, error_code: str | None, errs: Sequence[str] = ()) -> str:
        if self.soft_check_failure(status, error_code, errs):
            assert self.check_fallback is not None
            return self.check_fallback
        return self.fallback_value()


@dataclass(frozen=True, slots=True)
class AiOutcome:
    ok: bool
    output: dict[str, Any] | None
    """The validated output when ok (Pydantic-dumped when an output model was given)."""
    status: str
    """ai_call status of the last attempt or skip."""
    attempts: int
    """HTTP attempts made (0, 1 or 2)."""
    fallback: str
    """`none` when ok, else the fallback the caller must use."""
    tap_only_reason: str | None = None
    """Set when this call switched the session to tap_only (conversation jobs only)."""
    validation_errors: tuple[str, ...] = ()
    rows_written: int = 0
    """`ai_call` rows this call wrote (one per attempt or skip)."""


class Gateway(Protocol):
    """Implemented by `AiGateway` (OpenRouter) and `FakeGateway` (scripted, no network)."""

    async def run(self, req: AiRequest) -> AiOutcome: ...

    async def record_skip(self, req: AiRequest, *, status: str, fallback: str) -> None:
        """Write an `ai_call` row for a call the job decided not to make (for example the word
        budget policy, §2 rule 2). No HTTP call, no budget used."""
        ...
