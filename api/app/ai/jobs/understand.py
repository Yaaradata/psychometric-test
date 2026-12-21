"""Jobs 2 + 3: `understand` (ai-call-design §6, §10). One call per typed answer.

The caller has already masked the text. Order (§10): word-list distress hit -> pause with no AI
call; else call the model -> an AI distress flag pauses too, and nothing else is used. Code then
keeps only what it can verify: items whose slot and codes were offered, career IDs that are both
in the shortlist and live in the KB (BE9), and a reply grounded in the snippets passed in. The
student's text is data: it goes only into `student_text`, and the output is plain text checked by
the guardrails (no markup, no links, no Tamil script). Never raises for a model problem.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.types import (
    FALLBACK_NONE,
    FALLBACK_TAP_ONLY,
    INVALID,
    OK,
    SKIPPED_BUDGET,
    Budget,
    CallRecord,
    Gateway,
    Recorder,
)
from app.safety.distress import NONE as NO_DISTRESS
from app.safety.distress import AiFlag, DistressResult, combine
from app.safety.guardrails import (
    GuardrailRules,
    check_output,
    insert_exam_dates_line,
    word_count,
)

JOB = "understand"
VERSION = "1.0"
PROMPT_DIR = Path(__file__).resolve().parents[4] / "prompts" / JOB / f"v{VERSION}"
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
    student_text: str  # masked by the caller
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
    from_ai: bool = False
    fallback: str = FALLBACK_NONE
    dropped: tuple[str, ...] = field(default=())  # what code removed, for the ai_call row


def load_prompt() -> tuple[str, dict[str, Any]]:
    return (
        (PROMPT_DIR / "system.md").read_text(encoding="utf-8"),
        json.loads((PROMPT_DIR / "schema.json").read_text(encoding="utf-8")),
    )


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
    level, source = combine(word_list, ai_flag)  # type: ignore[arg-type]
    return UnderstandResult(
        kind="unclear", pause=True, distress_level=level, distress_source=source, from_ai=from_ai
    )


def _raw_distress(output: Mapping[str, Any] | None) -> str | None:
    """Fail safe (SEC-S3): an alarm in an otherwise invalid response still pauses."""
    d = (output or {}).get("distress")
    return d if isinstance(d, str) and d != "none" else None


async def run_understand(
    req: UnderstandRequest,
    *,
    gateway: Gateway,
    recorder: Recorder,
    budget: Budget,
    rules: GuardrailRules,
    live_career_ids: Collection[str],
    word_list: DistressResult = NO_DISTRESS,
) -> UnderstandResult:
    if word_list.level > 0:
        return _pause(word_list, None, from_ai=False)  # §10: no AI call after a word-list hit
    if not budget.ai_enabled or budget.remaining < 1:
        recorder.record(CallRecord(JOB, req.current_slot, 0, SKIPPED_BUDGET, FALLBACK_TAP_ONLY))
        return UnderstandResult("unclear", reask=True, tap_only=True, fallback=FALLBACK_TAP_ONLY)
    system, schema = load_prompt()
    last_status = INVALID
    for attempt in (1, 2):
        res = await gateway.call(
            job=JOB, slot=req.current_slot, attempt=attempt, system=system,
            user=req.document(), schema=schema, version=VERSION,
        )  # fmt: skip
        last_status = res.status
        if res.status == OK and res.output is not None:
            if flag := _raw_distress(res.output):
                return _pause(word_list, flag, from_ai=True)
            try:
                out = UnderstandOutput.model_validate(res.output)
            except ValidationError as e:
                errs = tuple(f"schema:{x['type']}" for x in e.errors())
                recorder.record(CallRecord(JOB, req.current_slot, attempt, INVALID,
                                           validation_errors=errs))  # fmt: skip
                last_status = INVALID
                continue
            return accept(out, req, rules, live_career_ids)
        if not res.retryable:
            break  # config/credit problem or a refused call: fall back at once
    recorder.record(CallRecord(JOB, req.current_slot, 2, last_status, FALLBACK_TAP_ONLY))
    return UnderstandResult("unclear", reask=True, tap_only=True, fallback=FALLBACK_TAP_ONLY)
