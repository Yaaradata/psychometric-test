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
    clarified: bool = False
    """A contradiction clarifier was asked (or skipped as over the limit). At most one (FR-16)."""
    highlighted: bool = False
    """Changed silently by a contradiction: highlighted on the confirmation card (§4.4)."""
    other_words: str | None = None
    """The student's own words after "Other" / "Got a seat" (masked, ≤ 120 chars)."""
    group_words: str | None = None
    """12th group only: the words that led to a confirmed group. They add the subjects the student
    named to the subject lists, and are never shown."""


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
    pending: dict[str, Any] | None = None
    """A sub-step inside the current question (not counted unless noted): a contradiction
    clarifier `{"kind": "clarifier", "slot", "old", "new"}` (counted when asked), the Other text
    box `{"kind": "other_text", "slot"}`, or the 12th-group check
    `{"kind": "group_check", "choices": [...], "words", "rule": bool}`."""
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
        """Flat `slot → value` view of what is filled (option lists depend on it)."""
        out: dict[str, Any] = {"stage": self.stage}
        for code, s in self.slots.items():
            if s.status == "filled":
                out[code] = s.value
        group = self.slots.get("education.group")
        if group is not None and (group.group_words or group.other_words):
            out["education.group_words"] = group.group_words or group.other_words
        return out

    def profile_doc(self) -> dict[str, Any]:
        """The conversation part of the structured profile (spec §5.2): nested, `unknown` kept,
        free text masked. The "Other" words sit beside their codes as `other_words`
        (`{slot: words}`); they are context only and the builder never reads them."""
        doc: dict[str, Any] = {"stage": self.stage}
        words: dict[str, str] = {}
        for code, s in self.slots.items():
            if code in ("stage",) or s.status == "open":
                continue
            value: Any = s.value
            if code == "idea" and isinstance(value, dict):
                value = {k: value[k] for k in ("text", "matched_career_ids") if k in value}
            node = doc
            parts = code.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
                if not isinstance(node, dict):  # "idea" text vs "idea.source"
                    break
            else:
                if (
                    parts[-1] in node
                    and isinstance(node[parts[-1]], dict)
                    and isinstance(value, dict)
                ):
                    node[parts[-1]].update(value)
                else:
                    node[parts[-1]] = value
            if s.other_words:
                words[code] = s.other_words
        doc["other_words"] = words
        doc["questions_asked_by_student"] = list(self.student_questions)
        doc["unknown_slots"] = list(self.unknown_slots)
        doc["profile_confirmed"] = self.profile_confirmed
        return doc
