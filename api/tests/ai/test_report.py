"""AI5 `report` job (ai-call-design §7): recorded fixtures, FakeGateway, no network."""

from __future__ import annotations

import asyncio
import copy
import csv
import json
import time
from pathlib import Path
from typing import Any

import pytest

from app.ai.jobs.report import (
    FALLBACK_TEMPLATE,
    PARTS,
    SOURCE_AI,
    SOURCE_TEMPLATE,
    TIMEOUT,
    Part,
    ReportOutput,
    ReportResult,
    Timing,
    container_ids,
    ids_by_part,
    model_input,
    run_report,
)
from app.ai.prompts import PROMPT_JOBS, Prompt, load_prompt
from app.ai.types import INVALID, GatewayResult, ListRecorder
from app.safety.guardrails import EXAM_DATES_LINE, GuardrailRules
from tests.ai.fake_gateway import FakeGateway
from tests.ai.fake_report_template import fake_template

FIX = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[3]
PROMPT: Prompt = load_prompt(REPO / "prompts", "report", PROMPT_JOBS["report"])
DOC: dict[str, Any] = json.loads((FIX / "report_doc.json").read_text())
VALID: dict[str, Any] = json.loads((FIX / "report_reply_valid.json").read_text())
with (REPO / "docs/brief/kb-release1/banned_phrases.csv").open(encoding="utf-8") as f:
    BANNED = tuple(r["phrase"] for r in csv.DictReader(f))
TITLES = {  # live KB titles and aliases -> ID (a slice; only some are in the container)
    "Doctor": "CA_DOCTOR", "Nurse": "CA_NURSE", "Physiotherapist": "CA_PHYSIO",
    "Pharmacist": "CA_PHARMACIST", "MBBS": "CO_MBBS", "B.Sc Nursing": "CO_BSC_NURSING",
    "BPT": "CO_BPT", "B.Pharm": "CO_BPHARM", "NEET-UG": "EX_NEET_UG", "JEE Main": "EX_JEE_MAIN",
}  # fmt: skip
RULES = GuardrailRules(
    banned_phrases=BANNED, exam_names=("NEET-UG", "JEE Main"), title_index=TITLES
)
# The production timing divided by 100: 0.30 s per attempt, 0.03 s delay, 0.35 s user bound.
FAST = Timing(deadline_s=0.34, attempt_s=0.30, retry_delay_s=0.03, min_retry_s=0.08)


def reply(**texts: str | None) -> dict[str, Any]:
    """The valid reply with some part texts replaced (None = the part is null)."""
    r = copy.deepcopy(VALID)
    for k, v in texts.items():
        if v is None:
            r[k] = None
        else:
            r[k]["text"] = v
    return r


async def run(
    replies: list[GatewayResult | dict[str, Any]], doc: dict[str, Any] = DOC
) -> tuple[ReportResult, FakeGateway, ListRecorder]:
    gw, rec = FakeGateway({"report": replies}), ListRecorder()
    res = await run_report(
        doc,
        gateway=gw,
        recorder=rec,
        rules=RULES,
        template=lambda: fake_template(doc),
        prompt=PROMPT,
        timing=FAST,
    )
    return res, gw, rec


def errors(rec: ListRecorder) -> list[str]:
    return [e for r in rec.rows for e in r.validation_errors]


def test_schema_matches_model() -> None:
    schema = PROMPT.schema
    assert schema["required"] == list(PARTS) == list(ReportOutput.model_fields)
    assert set(schema["properties"]) == set(PARTS)
    part = schema["$defs"]["part"]
    assert part["required"] == list(Part.model_fields) and part["additionalProperties"] is False
    assert part["properties"]["text"]["maxLength"] == 4000
    nullable = {k for k, v in schema["properties"].items() if "anyOf" in v}
    assert nullable == {"part3", "semester_plan"}


async def test_valid_fixture_is_ai_with_container_ids() -> None:
    res, gw, rec = await run([VALID])
    assert res.source == SOURCE_AI and rec.rows == [] and len(gw.calls) == 1
    used = {i for p in res.parts.values() if p for i in p.ids_used}
    assert used <= container_ids(DOC)
    expected = {"CA_DOCTOR", "CA_NURSE", "CA_PHYSIO", "EX_NEET_UG", "CO_MBBS", "AT_1", "AT_3"}
    assert expected <= used
    assert gw.calls[0]["user"] == model_input(DOC) and gw.calls[0]["version"] == "1.0"


async def test_ac46_course_not_in_container_uses_template() -> None:
    bad = reply(part5=VALID["part5"]["text"].replace("study BPT", "study B.Pharm"))
    res, gw, rec = await run([bad, bad])
    assert res.source == SOURCE_TEMPLATE and len(gw.calls) == 2
    assert "part5:kb_title:CO_BPHARM:B.Pharm" in errors(rec)
    assert rec.rows[-1].fallback == FALLBACK_TEMPLATE and rec.rows[-1].attempt == 2


async def test_any_gateway_exception_retries_once_then_template_within_bound() -> None:
    class Boom(FakeGateway):
        async def call(self, *, job: str, **kw: Any) -> GatewayResult:
            self.calls.append({"job": job, **kw})
            raise RuntimeError("provider exploded")

    gw, rec = Boom({}), ListRecorder()
    t0 = time.monotonic()
    res = await run_report(
        DOC,
        gateway=gw,
        recorder=rec,
        rules=RULES,
        template=lambda: fake_template(DOC),
        prompt=PROMPT,
        timing=FAST,
    )
    assert time.monotonic() - t0 <= 0.35
    assert res.source == SOURCE_TEMPLATE and len(gw.calls) == 2
    assert [(r.status, r.attempt) for r in rec.rows] == [("error", 1), ("error", 2), ("error", 2)]
    assert rec.rows[-1].fallback == FALLBACK_TEMPLATE


async def test_dont_forget_it_is_not_a_drop_it_phrase() -> None:
    res, _, _ = await run([reply(part3="Don't forget it: your idea fits well with this path.")])
    assert res.source == SOURCE_AI


async def test_ac46_id_not_in_container_uses_template() -> None:
    bad = copy.deepcopy(VALID)
    bad["part5"]["ids_used"].append("CO_BPHARM")
    res, _, rec = await run([bad, bad])
    assert res.source == SOURCE_TEMPLATE and "part5:kb_id:CO_BPHARM" in errors(rec)


async def test_ac45_two_timeouts_template_within_bound() -> None:
    class SlowTimeouts(FakeGateway):
        async def call(self, *, job: str, **kw: Any) -> GatewayResult:
            await asyncio.sleep(0.1)  # the gateway's own timeout fires
            return await super().call(job=job, **kw)

    gw, rec = (
        SlowTimeouts({"report": [GatewayResult(TIMEOUT), GatewayResult(TIMEOUT)]}),
        ListRecorder(),
    )
    t0 = time.monotonic()
    res = await run_report(
        DOC,
        gateway=gw,
        recorder=rec,
        rules=RULES,
        template=lambda: fake_template(DOC),
        prompt=PROMPT,
        timing=FAST,
    )
    assert time.monotonic() - t0 <= 0.35
    assert res.source == SOURCE_TEMPLATE and len(gw.calls) == 2
    assert res.parts == fake_template(DOC)  # the template from the same container
    assert rec.rows[-1].status == TIMEOUT and rec.rows[-1].fallback == FALLBACK_TEMPLATE
    assert [r.attempt for r in rec.rows] == [2]  # the gateway wrote rows for attempts 1 and 2


async def test_ac45_hung_call_is_cut_at_the_deadline_without_a_late_retry() -> None:
    class Hang(FakeGateway):
        async def call(self, *, job: str, **kw: Any) -> GatewayResult:
            self.calls.append({"job": job, **kw})
            await asyncio.sleep(60)
            raise AssertionError("unreachable")

    gw, rec = Hang({}), ListRecorder()
    t0 = time.monotonic()
    res = await run_report(
        DOC,
        gateway=gw,
        recorder=rec,
        rules=RULES,
        template=lambda: fake_template(DOC),
        prompt=PROMPT,
        timing=FAST,
    )
    assert time.monotonic() - t0 <= 0.35
    assert res.source == SOURCE_TEMPLATE and len(gw.calls) == 1  # no retry past the 35 s bound
    assert [r.status for r in rec.rows] == [TIMEOUT, TIMEOUT]
    assert [r.attempt for r in rec.rows] == [1, 1]  # the retry never ran: the fallback says 1


async def test_ac47_code_inserts_missing_exam_dates_line() -> None:
    no_line = VALID["part4"]["text"].replace(
        " Check the official website for this year's dates.", ""
    )
    res, _, _ = await run([reply(part4=no_line)])
    assert res.source == SOURCE_AI
    p4 = res.parts["part4"]
    assert p4 is not None and f"Next, write NEET-UG. {EXAM_DATES_LINE}" in p4.text


@pytest.mark.parametrize(
    "text, code",
    [
        ("Your main pathway is Doctor. NEET-UG is held in May. Then study MBBS.", "number:date"),
        ("Your main pathway is Doctor. Study MBBS for about ₹50,000 a year.", "number:money"),
        ("Your main pathway is Doctor. Aim for a cut-off of 600 marks.", "number:marks"),
        ("Your main pathway is Doctor. Get a rank under 5000 in the exam.", "number:marks"),
        ("Your main pathway is Doctor. Study MBBS at AIIMS.", "college:AIIMS"),
        ("Your main pathway is Doctor. Start in 2027.", "number:year"),
    ],
)
async def test_ac47_dates_money_cutoffs_colleges_use_template(text: str, code: str) -> None:
    res, _, rec = await run([reply(part4=text)] * 2)
    assert res.source == SOURCE_TEMPLATE
    assert any(e.startswith(f"part4:{code}") for e in errors(rec)), errors(rec)


@pytest.mark.parametrize("phrase", ["guaranteed", "best career", "you can't", "100% placement"])
async def test_ac68_banned_phrase_never_shown(phrase: str) -> None:
    res, _, rec = await run([reply(part7=f"Talk it over: this is {phrase} for you?")] * 2)
    assert res.source == SOURCE_TEMPLATE
    assert all(phrase not in (p.text if p else "") for p in res.parts.values())
    assert any("banned_phrase" in e for e in errors(rec))


@pytest.mark.parametrize(
    "line",
    [
        "Maybe you should drop this idea.",
        "It may be wise to give up on it.",
        "You could let go of your dream.",
        "Doctor is a wrong choice for you.",
        "This path is not meant for you.",
        "Please reconsider your idea.",
    ],
)
async def test_ac42_no_drop_it_wording_for_low_fit_at_confidence_5(line: str) -> None:
    assert DOC["idea"]["fit"] == "low" and DOC["profile_codes"]["idea_confidence"] == 5
    res, _, rec = await run([reply(part3=f"Your idea is becoming a Doctor. {line}")] * 2)
    assert res.source == SOURCE_TEMPLATE
    assert any("drop_it" in e or "banned_phrase" in e for e in errors(rec)), errors(rec)


async def test_ac42_honest_kind_wording_passes() -> None:
    res, _, _ = await run([VALID])
    p3 = res.parts["part3"]
    assert res.source == SOURCE_AI and p3 is not None and "low fit" in p3.text


async def test_a_long_report_has_no_word_limit() -> None:
    filler = "Keep reading about health and care every week. " * 13  # 104 words per part
    long4 = VALID["part4"]["text"] + " " + filler * 2
    res, gw, rec = await run([reply(part1=filler, part2=filler, part4=long4, part7=filler)])
    assert res.source == SOURCE_AI and rec.rows == [] and len(gw.calls) == 1


def test_model_input_has_no_word_budgets_and_lists_the_ids_per_part() -> None:
    sent = model_input(DOC)
    assert "word_budgets" not in sent and {**sent, "word_budgets": DOC["word_budgets"]} == {
        **DOC, "ids_by_part": ids_by_part(DOC),
    }  # fmt: skip
    ids = sent["ids_by_part"]
    assert set(ids) == set(PARTS)
    assert {i for v in ids.values() for i in v} <= container_ids(DOC)
    assert {a["id"] for a in DOC["next_actions"]} <= set(ids["part6"])
    assert set(ids["part2"]) == {"HLT", "PPL", "NAT"}


async def test_field_name_in_ids_used_is_dropped_but_an_unknown_id_still_fails() -> None:
    tagged = copy.deepcopy(VALID)
    tagged["part2"]["ids_used"] += ["interests", "worth_exploring"]
    tagged["part1"]["ids_used"].append("profile_codes")
    res, _, rec = await run([tagged])
    assert res.source == SOURCE_AI and rec.rows == []
    assert all("interests" not in p.ids_used for p in res.parts.values() if p)

    tagged["part2"]["ids_used"].append("made_up")
    res, _, rec = await run([tagged] * 2)
    assert res.source == SOURCE_TEMPLATE and "part2:kb_id:made_up" in errors(rec)


async def test_structure_checks() -> None:
    _, _, rec = await run([reply(part3=None)] * 2)
    assert "presence:part3" in errors(rec)
    one_alt = "Nurse: finish Class 12 with Biology, study B.Sc Nursing, then work in a hospital."
    _, _, rec = await run([reply(part5=one_alt)] * 2)
    assert "part5:missing_alternative:CA_PHYSIO" in errors(rec)
    two = copy.deepcopy(VALID)
    two["part6"]["ids_used"].remove("AT_2")
    _, _, rec = await run([two, two])
    assert "part6:actions:AT_2" in errors(rec)


async def test_schema_failure_then_valid_retry_is_ai() -> None:
    bad = copy.deepcopy(VALID)
    bad["part8"] = {"text": "x", "ids_used": []}
    res, gw, rec = await run([bad, VALID])
    assert res.source == SOURCE_AI and len(gw.calls) == 2
    assert [r.status for r in rec.rows] == [INVALID]
    assert any(e.startswith("schema:extra_forbidden") for e in errors(rec))


async def test_non_retryable_falls_back_at_once() -> None:
    res, gw, rec = await run([GatewayResult("skipped_disabled", retryable=False)])
    assert res.source == SOURCE_TEMPLATE and len(gw.calls) == 1
    assert rec.rows[-1].fallback == FALLBACK_TEMPLATE and rec.rows[-1].attempt == 1


@pytest.mark.parametrize(
    "line",
    [
        "This does not mean you cannot become a doctor.",
        "It doesn't mean you can't reach your goal.",
        "A hard subject never means you cannot do it.",
    ],
)
async def test_negated_you_cannot_is_encouragement(line: str) -> None:
    """Found on the owner's laptop: Claude wrote "This does not mean you cannot become a doctor"."""
    p3 = VALID["part3"]["text"] + " " + line
    res, _, _ = await run([reply(part3=p3)])
    assert res.source == SOURCE_AI


async def test_plain_you_cannot_still_fails() -> None:
    p3 = VALID["part3"]["text"] + " You cannot become a doctor."
    res, _, rec = await run([reply(part3=p3)] * 2)
    assert res.source == SOURCE_TEMPLATE and "part3:banned_phrase:you cannot" in errors(rec)
