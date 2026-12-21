import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from app.ai.jobs.word import WordOutput, WordRequest, WordResult, load_prompt, run_word
from app.ai.types import (
    FALLBACK_STANDARD,
    FALLBACK_TAP_ONLY,
    INVALID,
    SKIPPED_BUDGET,
    SKIPPED_DISABLED,
    Budget,
    GatewayResult,
    ListRecorder,
)
from app.safety.guardrails import GuardrailRules
from tests.ai.fake_gateway import FakeGateway

R: dict[str, dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures" / "word_replies.json").read_text()
)
STD = "Roughly what marks are you expecting in 12th?"
REQ = WordRequest(
    slot="education.marks_band", stage="studying_12th", standard_wording=STD,
    options=["Below 60%", "60–75%", "75–90%", "Above 90%", "Not sure"],
)  # fmt: skip
RULES = GuardrailRules(banned_phrases=("guaranteed seat", "surely"))
OK_BUDGET = Budget(remaining=20, remaining_applicable_slots=8)
KW = {"education.marks_band": ["marks"], "education.stream": ["stream", "subjects"]}


async def run(
    replies: Sequence[GatewayResult | dict[str, Any]],
    budget: Budget = OK_BUDGET,
    kw: Mapping[str, Sequence[str]] | None = None,
    req: WordRequest = REQ,
) -> tuple[WordResult, FakeGateway, ListRecorder]:
    gw, rec = FakeGateway({"word": list(replies)}), ListRecorder()
    res = await run_word(
        req, session_id="s1", gateway=gw, recorder=rec, budget=budget, rules=RULES,
        slot_keywords=kw,
    )  # fmt: skip
    return res, gw, rec


def test_schema_is_valid_json_schema_and_matches_model() -> None:
    _, schema = load_prompt()
    Draft202012Validator.check_schema(schema)
    model = WordOutput.model_json_schema()
    assert set(schema["required"]) == set(model["required"])
    assert set(schema["properties"]) == set(model["properties"])
    assert schema["additionalProperties"] is False
    assert schema["properties"]["text"]["maxLength"] == model["properties"]["text"]["maxLength"]
    v = Draft202012Validator(schema)
    assert v.is_valid(R["good"]) and not v.is_valid(R["extra_key"])


async def test_good_reply_is_used() -> None:
    res, gw, rec = await run([R["good"]])
    assert res.from_ai and res.text == R["good"]["text"] and not rec.rows and not rec.marks
    assert len(gw.calls) == 1
    assert gw.calls[0]["session_id"] == "s1" and len(gw.calls[0]["prompt_sha"]) == 64


async def test_contractions_are_not_new_options() -> None:
    reply = {"slot": REQ.slot, "text": "What's the score you're expecting in 12th?"}
    res, _, rec = await run([reply])
    assert res.from_ai and not rec.marks


async def test_26_words_falls_back_to_standard_wording() -> None:
    res, gw, rec = await run([R["words_26"], R["words_26"]])
    assert (res.text, res.from_ai, res.tap_only) == (STD, False, True)
    assert res.tap_only_reason == "ai_failed" and len(gw.calls) == 2  # retried once
    assert rec.marks[0]["status"] == INVALID and "words:26>25" in rec.marks[0]["validation_errors"]
    assert rec.marks[0]["call_id"] == "call-1" and rec.marks[1]["call_id"] == "call-2"
    assert rec.marks[-1]["fallback"] == FALLBACK_TAP_ONLY and not rec.rows


async def test_two_questions_falls_back() -> None:
    res, _, rec = await run([R["two_questions"]] * 2)
    assert res.text == STD and "not_one_question" in rec.marks[0]["validation_errors"]


@pytest.mark.parametrize("key", ["adds_option", "adds_list"])
async def test_reply_that_adds_an_option_is_rejected(key: str) -> None:
    res, _, rec = await run([R[key]] * 2)
    assert res.text == STD
    assert any(e.startswith("new_option") for e in rec.marks[0]["validation_errors"])


@pytest.mark.parametrize(
    "key,err",
    [("wrong_slot", "slot_mismatch"), ("new_number", "new_number"), ("banned", "banned_phrase"),
     ("no_question_mark", "not_one_question"), ("extra_key", "schema")],
)  # fmt: skip
async def test_other_checks(key: str, err: str) -> None:
    res, _, rec = await run([R[key]] * 2)
    assert res.text == STD
    assert any(e.startswith(err) for e in rec.marks[0]["validation_errors"])


async def test_other_slot_keyword_rejected() -> None:
    bad = {"slot": REQ.slot, "text": "Which stream and marks do you expect?"}
    res, _, rec = await run([bad, bad], kw=KW)
    assert res.text == STD and any("other_slot" in e for e in rec.marks[0]["validation_errors"])


async def test_second_attempt_can_succeed() -> None:
    res, gw, rec = await run([R["words_26"], R["good"]])
    assert res.from_ai and len(gw.calls) == 2 and len(rec.marks) == 1 and not res.tap_only


async def test_low_budget_makes_no_call() -> None:
    res, gw, rec = await run([], Budget(remaining=5, remaining_applicable_slots=4))
    assert res.text == STD and res.fallback == FALLBACK_STANDARD and not gw.calls
    assert not res.tap_only
    assert [(r.status, r.fallback) for r in rec.rows] == [(SKIPPED_BUDGET, FALLBACK_STANDARD)]


async def test_kill_switch_makes_no_call_and_goes_tap_only() -> None:
    res, gw, rec = await run([], Budget(20, 1, ai_enabled=False))
    assert res.text == STD and not gw.calls
    assert res.tap_only and res.tap_only_reason == "ai_disabled"
    assert [r.status for r in rec.rows] == [SKIPPED_DISABLED]


async def test_timeout_twice_marks_status_and_tap_only() -> None:
    res, _, rec = await run([GatewayResult("timeout")] * 2)
    assert res.text == STD and res.tap_only
    assert rec.marks[-1]["status"] == "timeout" and rec.marks[-1]["fallback"] == FALLBACK_TAP_ONLY


async def test_no_retry_on_config_error() -> None:
    res, gw, rec = await run([GatewayResult("error", retryable=False)])
    assert len(gw.calls) == 1 and res.text == STD and rec.marks[-1]["status"] == "error"


async def test_request_document_has_at_most_two_turns() -> None:
    turns = [{"role": "bot", "text": str(i)} for i in range(4)]
    req = WordRequest("s", "st", STD, [], recent_turns=turns)
    assert len(req.document()["recent_turns"]) == 2
