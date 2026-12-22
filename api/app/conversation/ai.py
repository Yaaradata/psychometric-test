"""The controller's two AI calls, made only through the AI2 gateway interface (`Gateway.run`).

ADR-0003: code drives, AI talks. These helpers build the input document (ai-call-design §5, §6),
give the gateway the output model and the job checks, and hand back either a checked result or
`None`. They never choose a slot, count, or end the conversation.

The prompts themselves (`prompts/word`, `prompts/understand`) belong to the AI jobs (AI3, AI4).
When the registry has no prompt for a job, the call is not made: `word` → standard wording,
`understand` → `unclear` (spec §4.3 step 5, "AI has failed").
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.ai import contracts as c
from app.ai.contracts import AiOutcome, AiRequest, Gateway
from app.ai.prompts import Prompt
from app.safety.guardrails import word_count
from app.safety.masker import MaskedText

MAX_WORDS = 25  # FR-15, AC-18


class WordOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot: str
    text: str = Field(max_length=200)


class UnderstandItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot: str
    value: str | list[str]
    confidence: float = Field(ge=0, le=1)


class UnderstandOut(BaseModel):
    """ai-call-design §6 output schema."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["answer", "dont_know", "student_question", "off_topic", "unclear"]
    items: list[UnderstandItem] = Field(max_length=6)
    reply: str | None = Field(max_length=300)
    distress: Literal["none", "stress", "self_harm"]
    suggested_career_ids: list[str] = Field(max_length=3)
    kb_ids_used: list[str] = Field(max_length=3)


@dataclass(frozen=True, slots=True)
class Snippet:
    """An approved KB row picked by code for a student question (≤ 60 words)."""

    id: str
    type: Literal["exam", "course", "career"]
    name: str
    text: str


def word_problems(text: str, slot: str, out_slot: str) -> list[str]:
    """AC-18 job checks: one question, ending in "?", ≤ 25 words, about the chosen slot."""
    errs: list[str] = []
    if out_slot != slot:
        errs.append("word:wrong_slot")
    t = text.strip()
    if t.count("?") != 1 or not t.endswith("?"):
        errs.append("word:not_one_question")
    if word_count(t) > MAX_WORDS:
        errs.append("word:too_long")
    if not t:
        errs.append("word:empty")
    return errs


def _word_validator(slot: str) -> Any:
    def check(out: dict[str, Any]) -> list[str]:
        return word_problems(str(out.get("text", "")), slot, str(out.get("slot", "")))

    return check


@dataclass(frozen=True, slots=True)
class AiResult:
    outcome: AiOutcome
    output: dict[str, Any] | None


class ConversationAi:
    """`word` and `understand` for one session, over any `Gateway` (real or `FakeGateway`)."""

    def __init__(self, gateway: Gateway, prompts: Mapping[str, Prompt]) -> None:
        self._gw = gateway
        self._prompts = prompts

    def has(self, job: str) -> bool:
        return job in self._prompts

    async def word(
        self,
        session_id: UUID,
        *,
        slot: str,
        stage: str,
        standard: str,
        options: Sequence[str],
        purpose: Literal["standard", "simpler"] = "standard",
    ) -> AiResult | None:
        prompt = self._prompts.get(c.WORD)
        if prompt is None:
            return None
        doc = {
            "job": c.WORD,
            "slot": slot,
            "stage": stage,
            "purpose": purpose,
            "standard_wording": standard,
            "options": list(options),
            "recent_turns": [],
        }
        req = AiRequest(
            job=c.WORD,
            session_id=session_id,
            prompt=prompt,
            user=doc,
            slot=slot,
            output_model=WordOut,
            validate=_word_validator(slot),
            fallback=c.FALLBACK_STANDARD,
        )
        out = await self._gw.run(req)
        return AiResult(out, out.output if out.ok else None)

    async def understand(
        self,
        session_id: UUID,
        *,
        stage: str,
        current_slot: str,
        question_shown: str,
        slots: Sequence[Mapping[str, Any]],
        snippets: Sequence[Snippet],
        text: MaskedText,
    ) -> AiResult | None:
        prompt = self._prompts.get(c.UNDERSTAND)
        if prompt is None:
            return None
        doc = {
            "job": c.UNDERSTAND,
            "stage": stage,
            "current_slot": current_slot,
            "question_shown": question_shown,
            "slots": [dict(s) for s in slots],
            "career_shortlist": [],
            "kb_snippets": [{"id": s.id, "type": s.type, "text": s.text} for s in snippets],
            "student_text": text,
        }
        req = AiRequest(
            job=c.UNDERSTAND,
            session_id=session_id,
            prompt=prompt,
            user=doc,
            slot=current_slot,
            output_model=UnderstandOut,
            fallback=c.FALLBACK_UNCLEAR,
        )
        out = await self._gw.run(req)
        return AiResult(out, out.output if out.ok else None)


_SENTENCE = re.compile(r"[.!?]+(?=\s|$)")


def sentence_count(text: str) -> int:
    return len([s for s in _SENTENCE.split(text.strip()) if s.strip()])
