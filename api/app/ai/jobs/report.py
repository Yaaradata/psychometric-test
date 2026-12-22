"""Job 4: `report` (ai-call-design §7, tech spec FR-44, FR-45, §8.1-8.3, ADR-0005).

The model only words the 7 parts from the input document the report writer built from the container
(IDs resolved to approved KB text). Code checks every reply; any failure, or a timeout, retries once
if it can still finish within the 35 s bound, and otherwise the report writer's template report from
the same container is used. Never raises for a model problem: the report never blocks.

The hook for BE12: `run_report(doc, gateway=, recorder=, rules=, template=, prompt=)`,
where `template()` returns the template report's parts for the same document.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.prompts import Prompt
from app.ai.types import INVALID, OK, CallRecord, Gateway, Recorder
from app.safety.guardrails import (
    GuardrailRules,
    banned_hits,
    check_output,
    insert_exam_dates_line,
)

_log = logging.getLogger(__name__)
JOB = "report"
VERSION = "1.0"
PARTS = ("part1", "part2", "part3", "part4", "part5", "part6", "part7", "semester_plan")
# Not a length rule for the report (the AI report has none): only stops a runaway reply.
MAX_PART_CHARS = 4000
FALLBACK_TEMPLATE = "template"  # ai_call.fallback (§9)
TIMEOUT = "timeout"  # ai_call.status (§9)
ERROR = "error"  # ai_call.status: the gateway raised something other than a timeout
SOURCE_AI, SOURCE_TEMPLATE = "ai", "template"  # report.source

# Named in the report system prompt (ai-call-design §7) on top of the KB `banned_phrases` list.
PROMPT_BANNED = ("best career", "guaranteed", "you can't", "you cannot", "not for people like you")
# "This does not mean you cannot become a doctor" encourages the student: a "you can't / you
# cannot" right after a negation ("does not mean", "doesn't mean", "never means") is not the
# discouraging phrase, so it is blanked before the prompt-banned check. The KB list still runs on
# the full text.
_NEGATED_CANNOT = re.compile(
    r"\b(?:does\s+not|doesn['\u2019]t|do\s+not|don['\u2019]t|never)\s+mean(?:s)?\s+(?:that\s+)?"
    r"you\s+(?:cannot|can\s*not|can['\u2019]t)\b",
    re.I,
)

# Telling the student to drop a low-fit idea (AC-42). The KB banned phrases catch the fixed
# phrases; this catches the wording around "your idea / dream / plan / it".
_DROP = re.compile(
    r"(?<!don't )(?<!don\u2019t )(?<!do not )(?<!never )"  # "don't forget it" is encouragement
    r"\b(?:drop|give up|giving up|quit|abandon|forget about|forget|let go of|move on from|"
    r"stop (?:thinking about|chasing|pursuing|dreaming of)|rethink|reconsider|walk away from)\s+"
    r"(?:on\s+)?(?:(?:your|this|that|the)\s+(?:own\s+)?(?:idea|dream|plan|goal|choice|wish|career)\b|it\b)",
    re.I,
)
_WRONG = re.compile(
    r"\b(?:wrong|bad|poor|unrealistic|not realistic)\s+(?:choice|idea|fit|option)\b|"
    r"\bnot (?:meant|right|suited) for you\b|\b(?:choose|pick) something else\b",
    re.I,
)


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=MAX_PART_CHARS)
    ids_used: list[str]


class ReportOutput(BaseModel):
    """Mirrors prompts/report/v1.0/schema.json (a contract test keeps them equal)."""

    model_config = ConfigDict(extra="forbid")
    part1: Part
    part2: Part
    part3: Part | None
    part4: Part
    part5: Part
    part6: Part
    part7: Part
    semester_plan: Part | None


@dataclass(frozen=True, slots=True)
class ReportResult:
    source: str  # ai | template
    parts: Mapping[str, Part | None]


@dataclass(frozen=True, slots=True)
class Timing:
    """ADR-0005: 30 s per attempt, retry after 3 s, the student sees a report within 35 s. The
    deadline keeps a margin for filling the template; a retry needs `min_retry_s` left."""

    deadline_s: float = 34.0
    attempt_s: float = 30.0
    retry_delay_s: float = 3.0
    min_retry_s: float = 8.0


def container_ids(doc: Mapping[str, Any]) -> frozenset[str]:
    """Every KB ID and code in the input document: the only IDs a part may use."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for k, v in node.items():
                if k in ("id", "career_id", "code") and isinstance(v, str):
                    found.add(v)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    found.update(
        x for x in doc.get("interests", {}).get("worth_exploring", []) if isinstance(x, str)
    )
    return frozenset(found)


def ids_by_part(doc: Mapping[str, Any]) -> dict[str, list[str]]:
    """The exact IDs each part can list in `ids_used`, so the model never has to work them out."""

    def ids(node: Any) -> list[str]:
        return sorted(container_ids({"x": node}))

    interests = doc.get("interests") or {}
    return {
        "part1": [],
        "part2": sorted({*ids(interests), *interests.get("worth_exploring", ())}),
        "part3": ids(doc.get("idea")),
        "part4": ids(doc.get("main")),
        "part5": ids(doc.get("alternatives")),
        "part6": ids([doc.get("next_actions"), doc.get("worry_lines")]),
        "part7": ids(doc.get("talk_it_over")),
        "semester_plan": ids(doc.get("semester_plan")),
    }


def model_input(doc: Mapping[str, Any]) -> dict[str, Any]:
    """What the model reads: the document without the template's word budgets (the AI report has no
    word limit), plus the IDs it may list per part."""
    return {
        **{k: v for k, v in doc.items() if k != "word_budgets"},
        "ids_by_part": ids_by_part(doc),
    }


def _field_names(node: Any) -> frozenset[str]:
    """Names of the input document's own fields ("interests", "worth_exploring"), at any depth."""
    if isinstance(node, Mapping):
        return frozenset(node).union(*(_field_names(v) for v in node.values()))
    if isinstance(node, list):
        return frozenset().union(*(_field_names(v) for v in node))
    return frozenset()


def finalise(
    out: ReportOutput, rules: GuardrailRules, doc: Mapping[str, Any]
) -> dict[str, Part | None]:
    """Insert the exam dates line where code must (§7); checks run on what will be shown.

    A field name of the input document in `ids_used` ("interests") names no fact, so it is dropped.
    Any other unknown ID stays and fails validate()."""
    fields = _field_names(doc) - container_ids(doc)
    parts: dict[str, Part | None] = {}
    for name in PARTS:
        p: Part | None = getattr(out, name)
        parts[name] = (
            None
            if p is None
            else Part(
                text=insert_exam_dates_line(p.text.strip(), rules.exam_names),
                ids_used=[i for i in p.ids_used if i not in fields],
            )
        )
    return parts


def validate(
    parts: Mapping[str, Part | None], doc: Mapping[str, Any], rules: GuardrailRules
) -> list[str]:
    """Job checks (§7, §8.3). Empty list = the AI report may be shown."""
    errs: list[str] = []
    allowed = container_ids(doc)
    idea = doc.get("idea")
    for name, expected in (("part3", idea), ("semester_plan", doc.get("semester_plan"))):
        if (parts[name] is None) != (expected is None):
            errs.append(f"presence:{name}")
    for name in PARTS:
        p = parts[name]
        if p is None:
            continue
        errs += [
            f"{name}:{v}"
            for v in check_output(p.text, rules, ids_used=p.ids_used, container_ids=allowed)
        ]
        kept = _NEGATED_CANNOT.sub(" ", p.text)
        errs += [f"{name}:banned_phrase:{h}" for h in banned_hits(kept, PROMPT_BANNED)]
    p5 = parts["part5"]
    for alt in doc.get("alternatives", []):
        if p5 is not None and not re.search(re.escape(alt["title"]), p5.text, re.I):
            errs.append(f"part5:missing_alternative:{alt['career_id']}")
    p6 = parts["part6"]
    actions = {a["id"] for a in doc.get("next_actions", [])}
    if p6 is not None and actions and set(p6.ids_used) & actions != actions:
        errs.append("part6:actions:" + ",".join(sorted(actions - set(p6.ids_used))))
    if idea is not None:
        for name in PARTS:
            p = parts[name]
            m = p is not None and (_DROP.search(p.text) or _WRONG.search(p.text))
            if m:
                errs.append(f"{name}:drop_it:{m.group(0)[:40]}")
    return errs


async def run_report(
    doc: Mapping[str, Any],
    *,
    gateway: Gateway,
    recorder: Recorder,
    rules: GuardrailRules,
    template: Callable[[], Mapping[str, Part | None]],
    prompt: Prompt,
    timing: Timing | None = None,
) -> ReportResult:
    """Word the report with AI, or return the template report. Ends within `timing.deadline_s`."""
    timing = timing or Timing()
    start = time.monotonic()
    # From the prompt registry (PROMPTS_DIR), never a path derived from __file__: the image keeps
    # prompts/ at /srv/prompts (YAA-202).
    system, schema = prompt.system, dict(prompt.schema)

    def left() -> float:
        return timing.deadline_s - (time.monotonic() - start)

    status = INVALID
    last_attempt = 0
    for attempt in (1, 2):
        if attempt == 2:
            if left() < timing.retry_delay_s + timing.min_retry_s:
                break  # a retry could not finish within the 35 s bound
            await asyncio.sleep(timing.retry_delay_s)
        last_attempt = attempt
        try:
            res = await asyncio.wait_for(
                gateway.call(
                    job=JOB,
                    slot="",
                    attempt=attempt,
                    system=system,
                    user=model_input(doc),
                    schema=schema,
                    version=VERSION,
                ),  # fmt: skip
                timeout=max(0.0, min(timing.attempt_s, left())),
            )
        except TimeoutError:
            status = TIMEOUT
            recorder.record(CallRecord(JOB, "", attempt, TIMEOUT))
            continue
        except Exception as e:  # noqa: BLE001 - ADR-0005: the report never blocks; not BaseException
            _log.warning("report gateway call raised %s (attempt %s)", type(e).__name__, attempt)
            status = ERROR
            recorder.record(
                CallRecord(JOB, "", attempt, ERROR, validation_errors=("gateway_exception",))
            )
            continue
        status = res.status
        if res.status == OK and res.output is not None:
            try:
                parts = finalise(ReportOutput.model_validate(res.output), rules, doc)
            except ValidationError as e:
                errs = [f"schema:{x['type']}:{'.'.join(map(str, x['loc']))}" for x in e.errors()]
            else:
                errs = validate(parts, doc, rules)
                if not errs:
                    return ReportResult(SOURCE_AI, parts)
            status = INVALID
            recorder.record(CallRecord(JOB, "", attempt, INVALID, validation_errors=tuple(errs)))
        elif not res.retryable:
            break  # config, credit, kill switch or breaker: the gateway wrote its own row
    recorder.record(CallRecord(JOB, "", last_attempt, status, FALLBACK_TEMPLATE))
    return ReportResult(SOURCE_TEMPLATE, template())
