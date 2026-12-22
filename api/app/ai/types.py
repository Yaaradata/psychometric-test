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


class Gateway(Protocol):
    async def call(
        self, *, job: str, slot: str, attempt: int, system: str, user: dict[str, Any],
        schema: dict[str, Any], version: str,
    ) -> GatewayResult: ...  # fmt: skip


@dataclass(frozen=True, slots=True)
class CallRecord:
    """A job-level `ai_call` row: a skip, an invalid response, or the final fallback."""

    job: str
    slot: str
    attempt: int
    status: str
    fallback: str = FALLBACK_NONE
    validation_errors: tuple[str, ...] = ()


class Recorder(Protocol):
    def record(self, rec: CallRecord) -> None: ...


@dataclass(frozen=True, slots=True)
class Budget:
    """What the per-session counters say right now (§2). `remaining` = cap - ai_calls_used."""

    remaining: int
    remaining_applicable_slots: int
    ai_enabled: bool = True


@dataclass
class ListRecorder:
    rows: list[CallRecord] = field(default_factory=list)

    def record(self, rec: CallRecord) -> None:
        self.rows.append(rec)
