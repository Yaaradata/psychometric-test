"""What the controller remembers between turns (spec §4.3 inputs, §5.1 `session` + `slot_state`).

Plain data, no behaviour. The controller works on a copy and the store saves the copy whole, so a
turn either happens completely or not at all.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

SlotStatus = Literal["open", "filled", "unknown"]


@dataclass
class SlotState:
    status: SlotStatus = "open"
    value: Any = None
    attempts: int = 0
    """Unclear answers on this slot (0..2). At 2 the slot is tap-only (FR-15)."""
    off_topic_streak: int = 0
    """Off-topic answers in a row on this slot. At 2 the slot is tap-only (FR-15)."""
    tap_only: bool = False
    asked: bool = False
    """Shown at least once (counted once, re-asks are free)."""


@dataclass
class DistressFlag:
    """A `distress_flag` row waiting to be written with the state (architecture §3, ADR-0008).
    Reviewers see level, source, masked excerpt, stage and date; never the session id."""

    level: Literal["stress", "self_harm"]
    source: Literal["word_list", "ai", "both"]
    masked_excerpt: str
    """`screen.excerpt()` of the masked text, ≤ 200 characters."""
    stage: str | None
    at: datetime


@dataclass
class ConversationState:
    release: str
    state: str = "NEW"
    mode: Literal["ai", "tap_only"] = "ai"
    mode_reason: str | None = None
    stage: str | None = None
    slots: dict[str, SlotState] = field(default_factory=dict)
    current_slot: str | None = None
    current_text: str | None = None
    current_source: Literal["ai", "standard"] | None = None
    questions_used: int = 0
    student_questions: list[str] = field(default_factory=list)
    """Masked student questions, in order. The first 3 are answered in chat (FR-17)."""
    clarity_before: int | None = None
    clock_seconds: float = 0.0
    """Conversation time for the 6:00 limit (gaps over 10 minutes are not counted)."""
    last_turn_at: datetime | None = None
    ai_calls_used: int = 0
    paused_from: str | None = None
    distress_level: Literal["stress", "self_harm"] | None = None
    resume_armed: bool = False
    """Set by a fresh GET /sessions/me during a self_harm pause; used once by distress/resume."""
    pending_distress_flag: DistressFlag | None = None
    """Set by a pause; the store writes the `distress_flag` row and clears it."""
    messages: list[dict[str, str]] = field(default_factory=list)
    """Bot lines for the next view only (cleared at the start of every turn)."""
    unknown_slots: list[str] = field(default_factory=list)
    nudging: bool = False
    """FR-49: the unknown stage slots were reopened as tap-only steps from the report."""
    idea_choices: list[tuple[str, str]] = field(default_factory=list)
    """(career id, title) offered at confirmation, at most 3 (FR-19)."""
    idea_choice: str | None = None
    """A career id from `idea_choices`, or "none"."""
    corrections: list[dict[str, Any]] = field(default_factory=list)
    """Tap edits made in the confirmation round: `{slot, value}`."""
    profile_confirmed: bool = False

    def slot(self, code: str) -> SlotState:
        return self.slots.setdefault(code, SlotState())

    def copy(self) -> ConversationState:
        return copy.deepcopy(self)

    def profile(self) -> dict[str, Any]:
        """Flat `slot → value` view of what is filled (the profile builder nests it, BE11)."""
        out: dict[str, Any] = {"stage": self.stage}
        for code, s in self.slots.items():
            if s.status == "filled":
                out[code] = s.value
        return out
