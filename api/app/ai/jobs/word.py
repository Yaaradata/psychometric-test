"""Job 1: `word` (ai-call-design §5). Word one question for the slot that code chose.

Code picks the slot and the options; the model only rewords `standard_wording`. Every reply is
checked here; any failure retries once, then the standard wording is shown. Two failed attempts
also switch the session to `tap_only` (spec §4.2). Never raises for a model problem.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.types import (
    FALLBACK_NONE,
    FALLBACK_STANDARD,
    FALLBACK_TAP_ONLY,
    INVALID,
    OK,
    SKIPPED_BUDGET,
    SKIPPED_DISABLED,
    Budget,
    CallRecord,
    Gateway,
    Recorder,
)
from app.safety.guardrails import GuardrailRules, check_output, word_count

JOB = "word"
VERSION = "1.0"
MAX_WORDS = 25
MAX_CHARS = 200
PROMPT_DIR = Path(__file__).resolve().parents[4] / "prompts" / JOB / f"v{VERSION}"


class WordOutput(BaseModel):
    """Mirrors prompts/word/v1.0/schema.json (a contract test keeps them equal)."""

    model_config = ConfigDict(extra="forbid")
    slot: str
    text: str = Field(max_length=MAX_CHARS)


@dataclass(frozen=True, slots=True)
class WordRequest:
    slot: str
    stage: str
    standard_wording: str
    options: Sequence[str]
    purpose: str = "standard"  # standard | simpler
    recent_turns: Sequence[Mapping[str, str]] = ()  # masked, already shown, at most 2

    def document(self) -> dict[str, Any]:
        return {
            "job": JOB, "slot": self.slot, "stage": self.stage, "purpose": self.purpose,
            "standard_wording": self.standard_wording, "options": list(self.options),
            "recent_turns": [dict(t) for t in self.recent_turns[-2:]],
        }  # fmt: skip


@dataclass(frozen=True, slots=True)
class WordResult:
    text: str
    from_ai: bool
    fallback: str = FALLBACK_NONE
    tap_only: bool = False  # the caller switches the session to tap_only
    tap_only_reason: str | None = None  # ai_disabled | ai_failed


def load_prompt() -> tuple[str, dict[str, Any]]:
    return (
        (PROMPT_DIR / "system.md").read_text(encoding="utf-8"),
        json.loads((PROMPT_DIR / "schema.json").read_text(encoding="utf-8")),
    )


def budget_allows_word(b: Budget) -> bool:
    """§2 rule 2: `understand` has priority; word only if remaining > applicable slots + 1."""
    return b.ai_enabled and b.remaining > b.remaining_applicable_slots + 1


_Q_COUNT = re.compile(r"[?？]")
_NUM = re.compile(r"\d+")
# A quoted or bracketed choice. A single quote counts only at a word edge, so the apostrophes in
# "What's ... you're" are not read as quote marks.
_QUOTED = re.compile(
    r"\"([^\"]{1,40})\"|“([^”]{1,40})”|\[([^\]]{1,40})\]|\(([^)]{1,40})\)"
    r"|(?<![A-Za-z0-9])['‘]([^'’‘]{1,40})['’](?![A-Za-z0-9])"
)


def validate(
    out: WordOutput,
    req: WordRequest,
    rules: GuardrailRules,
    slot_keywords: Mapping[str, Sequence[str]] | None = None,
) -> list[str]:
    """Job checks (§5). Empty list = the wording may be shown."""
    errs: list[str] = []
    text = out.text.strip()
    if out.slot != req.slot:
        errs.append(f"slot_mismatch:{out.slot}")
    if len(_Q_COUNT.findall(text)) != 1 or not text.endswith(("?", "？")):
        errs.append("not_one_question")
    if word_count(text) > MAX_WORDS:
        errs.append(f"words:{word_count(text)}>{MAX_WORDS}")
    low = text.lower()
    errs += _new_options(text, req)
    new_nums = set(_NUM.findall(text)) - set(_NUM.findall(req.standard_wording))
    if new_nums:
        errs.append("new_number:" + ",".join(sorted(new_nums)))
    errs += [
        str(v)
        for v in check_output(text, rules, max_chars=MAX_CHARS, container_ids=())
        if v.code != "words"
    ]
    if slot_keywords:
        own = {k.lower() for k in slot_keywords.get(req.slot, ())}
        for other, kws in slot_keywords.items():
            if other == req.slot:
                continue
            for k in kws:
                if k.lower() not in own and re.search(rf"\b{re.escape(k.lower())}\b", low):
                    errs.append(f"other_slot:{other}:{k}")
    return errs


def _new_options(text: str, req: WordRequest) -> list[str]:
    """Reject a quoted or bracketed choice, or an "x, y or z" list, that is not one of the
    slot's options or in the standard wording (the model must not offer new answers)."""
    known = [o.lower() for o in req.options] + [req.standard_wording.lower()]

    def seen(s: str) -> bool:
        s = s.strip().lower()
        return any(s == k or s in req.standard_wording.lower() for k in known)

    errs: list[str] = []
    for m in _QUOTED.finditer(text):
        cand = next(g for g in m.groups() if g is not None)
        if not seen(cand):
            errs.append(f"new_option:{cand.strip()[:30]}")
    lst = re.search(r"\b([\w\- ]{2,25}),\s*([\w\- ]{2,25}),?\s+or\s+([\w\- ]{2,25})\?", text)
    if lst and not all(seen(g) for g in lst.groups()):
        errs.append("new_option:list")
    return errs


@lru_cache(maxsize=1)
def _prompt() -> tuple[str, dict[str, Any], str]:
    system, schema = load_prompt()
    sha = hashlib.sha256((system + json.dumps(schema, sort_keys=True)).encode("utf-8")).hexdigest()
    return system, schema, sha


async def run_word(
    req: WordRequest,
    *,
    session_id: str,
    gateway: Gateway,
    recorder: Recorder,
    budget: Budget,
    rules: GuardrailRules,
    slot_keywords: Mapping[str, Sequence[str]] | None = None,
) -> WordResult:
    if not budget.ai_enabled:  # kill switch: no call; the session goes tap_only (ai_disabled)
        recorder.insert(
            CallRecord(JOB, session_id, req.slot, 0, SKIPPED_DISABLED, FALLBACK_TAP_ONLY)
        )
        return WordResult(req.standard_wording, False, FALLBACK_TAP_ONLY, True, "ai_disabled")
    if not budget_allows_word(budget):
        recorder.insert(CallRecord(JOB, session_id, req.slot, 0, SKIPPED_BUDGET, FALLBACK_STANDARD))
        return WordResult(req.standard_wording, False, FALLBACK_STANDARD)
    system, schema, sha = _prompt()
    last_id: str | None = None
    last_status = INVALID
    last_errs: tuple[str, ...] = ()
    for attempt in (1, 2):
        res = await gateway.call(
            job=JOB, session_id=session_id, slot=req.slot, attempt=attempt, system=system,
            prompt_sha=sha, user=req.document(), schema=schema, version=VERSION,
        )  # fmt: skip
        last_id, last_status, last_errs = res.call_id, res.status, ()
        if res.status == OK and res.output is not None:
            try:
                out = WordOutput.model_validate(res.output)
            except ValidationError as e:
                errs = [f"schema:{x['type']}" for x in e.errors()]
            else:
                errs = validate(out, req, rules, slot_keywords)
                if not errs:
                    return WordResult(out.text.strip(), True)
            # the gateway wrote `ok`; the job's checks failed, so the row becomes `invalid`
            last_status, last_errs = INVALID, tuple(errs)
            recorder.mark(last_id, status=INVALID, validation_errors=last_errs)
        elif not res.retryable:
            break  # config or credit problem: fall back at once
    recorder.mark(
        last_id, status=last_status, validation_errors=last_errs, fallback=FALLBACK_TAP_ONLY
    )
    return WordResult(req.standard_wording, False, FALLBACK_TAP_ONLY, True, "ai_failed")
