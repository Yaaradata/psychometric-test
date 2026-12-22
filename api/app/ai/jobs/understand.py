"""Jobs 2 + 3: `understand` (ai-call-design §6, §10). One call per typed answer.

The caller has already masked the text. Order (§10): word-list distress hit -> pause with no AI
call; else call the model -> an AI distress flag pauses too, and nothing else is used. Code then
keeps only what it can verify: items whose slot and codes were offered, career IDs that are both
in the shortlist and live in the KB (BE9), and a reply grounded in the snippets passed in. The
student's text is data: it goes only into `student_text`, and the output is plain text checked by
the guardrails (no markup, no links, no Tamil script). Never raises for a model problem.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.contracts import (
    FALLBACK_NONE,
    FALLBACK_TAP_ONLY,
    SKIPPED_BUDGET,
    SKIPPED_DISABLED,
    TAP_AI_DISABLED,
    TAP_AI_FAILURES,
    TAP_CAP,
    AiRequest,
    Gateway,
)
from app.ai.gateway import session_uuid
from app.ai.prompts import Prompt
from app.ai.types import Budget
from app.safety.distress import NONE as NO_DISTRESS
from app.safety.distress import AiFlag, DistressResult, combine
from app.safety.guardrails import (
    GuardrailRules,
    check_output,
    insert_exam_dates_line,
    word_count,
)
from app.safety.masker import MaskedText

JOB = "understand"
VERSION = "1.0"
FREE_TEXT = "<free_text>"
MIN_CONFIDENCE = 0.7
QUESTION_MAX_WORDS, QUESTION_MAX_SENTENCES, OFF_TOPIC_MAX_WORDS = 45, 2, 20
NO_INFO = "I don't have that information yet."  # FR-21 fallback line

Kind = Literal["answer", "dont_know", "student_question", "off_topic", "unclear"]


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    slot: str
    value: str | list[str] = Field(union_mode="left_to_right")
    confidence: float = Field(ge=0, le=1)


class UnderstandOutput(BaseModel):
    """Mirrors prompts/understand/v1.0/schema.json (a contract test keeps them equal)."""

    model_config = ConfigDict(extra="forbid")
    kind: Kind
    items: list[Item] = Field(max_length=6)
    reply: str | None = Field(max_length=300)
    distress: AiFlag
    suggested_career_ids: list[str] = Field(max_length=3)
    kb_ids_used: list[str] = Field(max_length=3)


@dataclass(frozen=True, slots=True)
class UnderstandRequest:
    stage: str
    current_slot: str
    question_shown: str
    student_text: MaskedText  # masked by the caller (the gateway refuses a plain str)
    slots: Mapping[str, Sequence[str]]  # slot -> allowed codes (<= 12 entries)
    career_shortlist: Sequence[Mapping[str, str]] = ()  # [{id, title}], <= 15, from the matcher
    kb_snippets: Sequence[Mapping[str, str]] = ()  # [{id, type, text}], <= 3, approved rows only

    def document(self) -> dict[str, Any]:
        return {
            "job": JOB, "stage": self.stage, "current_slot": self.current_slot,
            "question_shown": self.question_shown,
            "slots": [{"slot": s, "values": list(v)} for s, v in self.slots.items()],
            "career_shortlist": [dict(c) for c in self.career_shortlist[:15]],
            "kb_snippets": [dict(k) for k in self.kb_snippets[:3]],
            "student_text": self.student_text,
        }  # fmt: skip


@dataclass(frozen=True, slots=True)
class AcceptedItem:
    slot: str
    value: str | tuple[str, ...]
    confidence: float


@dataclass(frozen=True, slots=True)
class UnderstandResult:
    kind: Kind
    items: tuple[AcceptedItem, ...] = ()
    reply: str | None = None  # None -> the caller shows its standard line for `kind`
    suggested_career_ids: tuple[str, ...] = ()
    kb_ids_used: tuple[str, ...] = ()
    pause: bool = False  # distress: show the pause screen, nothing else continues
    distress_level: str | None = None  # distress_flag.level
    distress_source: str | None = None  # word_list | ai | both
    reask: bool = False  # attempts + 1 for the current slot
    tap_only: bool = False  # the retry failed or no budget: the session goes tap_only
    tap_only_reason: str | None = None  # ai_disabled | cap | breaker | ai_failures
    from_ai: bool = False
    fallback: str = FALLBACK_NONE
    dropped: tuple[str, ...] = field(default=())  # what code removed (for logs and tests)


_BOUNDARY = re.compile(r"[.!?]+(?=\s|$)")
_MARKUP = re.compile(r"[<>`]|\]\(|https?://|www\.", re.I)
_TAMIL = re.compile(r"[஀-௿]")


def _sentence_count(text: str) -> int:
    return len([s for s in _BOUNDARY.split(text) if s.strip()])


def _shown_reply(text: str, rules: GuardrailRules, max_words: int, ids: Sequence[str],
                 container: Collection[str]) -> tuple[str, list[str]]:  # fmt: skip
    """The text to show (exam dates line added by code) and every reason not to show it."""
    shown = insert_exam_dates_line(text, rules.exam_names)
    errs = [str(v) for v in check_output(shown, rules, ids_used=ids, container_ids=container)]
    if (n := word_count(text)) > max_words:
        errs.append(f"words:{n}>{max_words}")
    if _MARKUP.search(text):
        errs.append("markup")
    if _TAMIL.search(text):
        errs.append("not_english")
    return shown, errs


def accept(out: UnderstandOutput, req: UnderstandRequest, rules: GuardrailRules,
           live_career_ids: Collection[str]) -> UnderstandResult:  # fmt: skip
    """§6 code acceptance rules for a schema-valid, distress-free response."""
    dropped: list[str] = []
    items: list[AcceptedItem] = []
    for it in out.items:
        allowed = set(req.slots.get(it.slot, ())) - {FREE_TEXT}
        vals = [it.value] if isinstance(it.value, str) else it.value
        if it.slot not in req.slots:
            dropped.append(f"item_slot:{it.slot}")
        elif not vals or any(v not in allowed for v in vals):
            dropped.append(f"item_value:{it.slot}")
        elif it.confidence < MIN_CONFIDENCE:
            dropped.append(f"item_confidence:{it.slot}")
        elif all(a.slot != it.slot for a in items):
            v = it.value if isinstance(it.value, str) else tuple(it.value)
            items.append(AcceptedItem(it.slot, v, it.confidence))
    shortlist = {c["id"] for c in req.career_shortlist}
    careers: list[str] = []
    for cid in out.suggested_career_ids:
        if cid in shortlist and cid in live_career_ids and cid not in careers:
            careers.append(cid)
        else:
            dropped.append(f"career:{cid[:40]}")
    careers = careers[:3]

    reply: str | None = None
    kb_used: tuple[str, ...] = ()
    if out.kind == "student_question":
        snippet_ids = [k["id"] for k in req.kb_snippets]
        text = (out.reply or "").strip()
        ok = bool(text and snippet_ids and out.kb_ids_used)
        ok = ok and set(out.kb_ids_used) <= set(snippet_ids)
        ok = ok and _sentence_count(text) <= QUESTION_MAX_SENTENCES
        shown, errs = _shown_reply(text, rules, QUESTION_MAX_WORDS, out.kb_ids_used, snippet_ids)
        if ok and not errs:
            reply = shown
            kb_used = tuple(out.kb_ids_used)
        else:
            reply = NO_INFO
            dropped.append("reply:" + (",".join(errs) or "ungrounded"))
    elif out.kind == "off_topic" and out.reply:
        text = out.reply.strip()
        shown, errs = _shown_reply(text, rules, OFF_TOPIC_MAX_WORDS, (), ())
        if errs:
            dropped.append("reply:" + ",".join(errs))
        else:
            reply = shown

    free_text_slot = FREE_TEXT in req.slots.get(req.current_slot, ())
    filled = any(a.slot == req.current_slot for a in items) or (
        out.kind == "answer" and free_text_slot
    )
    reask = out.kind == "unclear" or (out.kind == "answer" and not filled)
    return UnderstandResult(
        kind=out.kind, items=tuple(items), reply=reply, suggested_career_ids=tuple(careers),
        kb_ids_used=kb_used, reask=reask, from_ai=True, dropped=tuple(dropped),
    )  # fmt: skip


def _pause(word_list: DistressResult, ai_flag: str | None, from_ai: bool) -> UnderstandResult:
    # An unknown flag string is passed through on purpose: `combine` fails it safe to self_harm.
    level, source = combine(word_list, cast(AiFlag | None, ai_flag))
    return UnderstandResult(
        kind="unclear", pause=True, distress_level=level, distress_source=source, from_ai=from_ai
    )


def _raw_distress(output: Mapping[str, Any] | None) -> str | None:
    """Fail safe (SEC-S3): an alarm in an otherwise invalid response still pauses."""
    d = (output or {}).get("distress")
    return d if isinstance(d, str) and d != "none" else None


def check(output: Mapping[str, Any]) -> list[str]:
    """The job check the gateway runs on each reply (empty = accept, else invalid and retry).

    The request has no `output_model` on purpose: the gateway would drop a schema-invalid reply
    before this check, and with it a distress alarm. So any reply with `distress != none` passes
    (the job then pauses and uses nothing else), and only the others are held to the schema.
    """
    if _raw_distress(output):
        return []
    try:
        UnderstandOutput.model_validate(output)
    except ValidationError as e:
        return [f"schema:{'.'.join(map(str, x['loc']))}:{x['type']}" for x in e.errors()][:20]
    return []


def _fallback(reason: str | None, fallback: str = FALLBACK_TAP_ONLY) -> UnderstandResult:
    return UnderstandResult(
        "unclear", reask=True, tap_only=True, fallback=fallback, tap_only_reason=reason
    )


async def run_understand(
    req: UnderstandRequest,
    *,
    session_id: str,
    gateway: Gateway,
    prompt: Prompt,
    budget: Budget,
    rules: GuardrailRules,
    live_career_ids: Collection[str],
    word_list: DistressResult = NO_DISTRESS,
) -> UnderstandResult:
    """Order (§10): word-list hit -> pause, no AI call, no row. Else one `gateway.run`: the
    gateway does the retry, the `ai_call` rows (one per attempt, final status) and the tap-only
    switch; this job supplies the check above and then applies the §6 acceptance rules."""
    if word_list.level > 0:
        return _pause(word_list, None, from_ai=False)
    ai = AiRequest(
        job=JOB, session_id=session_uuid(session_id), prompt=prompt, user=req.document(),
        slot=req.current_slot, fallback=FALLBACK_TAP_ONLY, validate=check,
    )  # fmt: skip
    if not budget.ai_enabled:  # kill switch: no call; the session goes tap_only (ai_disabled)
        await gateway.record_skip(ai, status=SKIPPED_DISABLED, fallback=FALLBACK_TAP_ONLY)
        return _fallback(TAP_AI_DISABLED)
    if budget.remaining < 1:
        await gateway.record_skip(ai, status=SKIPPED_BUDGET, fallback=FALLBACK_TAP_ONLY)
        return _fallback(TAP_CAP)
    out = await gateway.run(ai)
    if not out.ok or out.output is None:
        return _fallback(out.tap_only_reason or TAP_AI_FAILURES, out.fallback or FALLBACK_TAP_ONLY)
    if flag := _raw_distress(out.output):
        return _pause(word_list, flag, from_ai=True)
    return accept(UnderstandOutput.model_validate(out.output), req, rules, live_career_ids)
