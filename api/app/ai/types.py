"""Small contracts shared by the AI jobs (ai-call-design §3, §9).

The real gateway (OpenRouter, timeouts, atomic budget reservation, provider check, `ai_call` rows
for HTTP attempts) implements `Gateway`. Jobs depend only on these Protocols, so they are tested
with `FakeGateway` and need no network or database.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

# ai_call.status values (§9)
OK = "ok"
INVALID = "invalid"
SKIPPED_BUDGET = "skipped_budget"
SKIPPED_DISABLED = "skipped_disabled"
# ai_call.fallback values (§9)
FALLBACK_NONE = "none"
FALLBACK_STANDARD = "standard_wording"
FALLBACK_TAP_ONLY = "tap_only"


@dataclass(frozen=True, slots=True)
class GatewayResult:
    """One HTTP attempt. `status` is an ai_call status; `output` is the parsed JSON when ok."""

    status: str
    output: dict[str, Any] | None = None
    retryable: bool = True  # False for 400/401/402/403 (§3)
    call_id: str | None = None  # the `ai_call` row the gateway wrote for this attempt


class Gateway(Protocol):
    """One call = one HTTP attempt = one `ai_call` row, written by the gateway (status `ok` or the
    failure). A job that then rejects the reply updates that row with `Recorder.mark`, so the AI
    pass rate (status ok AND attempt 1) stays true. The gateway, not the job, waits the 3 s
    before attempt 2 and reserves the per-session budget; the job never sleeps."""

    async def call(
        self, *, job: str, session_id: str, slot: str, attempt: int, system: str,
        prompt_sha: str, user: dict[str, Any], schema: dict[str, Any], version: str,
    ) -> GatewayResult: ...  # fmt: skip


@dataclass(frozen=True, slots=True)
class CallRecord:
    """A new `ai_call` row. Jobs insert only for `skipped_*` (no HTTP attempt was made)."""

    job: str
    session_id: str
    slot: str
    attempt: int
    status: str
    fallback: str = FALLBACK_NONE
    validation_errors: tuple[str, ...] = ()


class Recorder(Protocol):
    def insert(self, rec: CallRecord) -> None: ...

    def mark(
        self, call_id: str | None, *, status: str, validation_errors: tuple[str, ...] = (),
        fallback: str = FALLBACK_NONE,
    ) -> None: ...  # fmt: skip


@dataclass(frozen=True, slots=True)
class Budget:
    """What the per-session counters say right now (§2). `remaining` = cap - ai_calls_used."""

    remaining: int
    remaining_applicable_slots: int
    ai_enabled: bool = True


@dataclass
class ListRecorder:
    """Test double: `rows` holds inserts; `marks` holds updates to gateway rows."""

    rows: list[CallRecord] = field(default_factory=list)
    marks: list[dict[str, Any]] = field(default_factory=list)

    def insert(self, rec: CallRecord) -> None:
        self.rows.append(rec)

    def mark(
        self, call_id: str | None, *, status: str, validation_errors: tuple[str, ...] = (),
        fallback: str = FALLBACK_NONE,
    ) -> None:  # fmt: skip
        self.marks.append(
            {"call_id": call_id, "status": status, "validation_errors": validation_errors,
             "fallback": fallback}
        )  # fmt: skip
