import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from app.ai.jobs.word import WordOutput, WordRequest, load_prompt, run_word
from app.ai.types import (
    FALLBACK_STANDARD,
    FALLBACK_TAP_ONLY,
    INVALID,
    SKIPPED_BUDGET,
    Budget,
    GatewayResult,
    ListRecorder,
)
from app.safety.guardrails import GuardrailRules
from tests.ai.fake_gateway import FakeGateway

R = json.loads((Path(__file__).parent / "fixtures" / "word_replies.json").read_text())
STD = "Roughly what marks are you expecting in 12th?"
REQ = WordRequest(
    slot="education.marks_band", stage="studying_12th", standard_wording=STD,
    options=["Below 60%", "60–75%", "75–90%", "Above 90%", "Not sure"],
)  # fmt: skip
RULES = GuardrailRules(banned_phrases=("guaranteed seat", "surely"))
OK_BUDGET = Budget(remaining=20, remaining_applicable_slots=8)
KW = {"education.marks_band": ["marks"], "education.stream": ["stream", "subjects"]}


async def run(replies, budget=OK_BUDGET, kw=None):
    gw, rec = FakeGateway({"word": replies}), ListRecorder()
    res = await run_word(
        REQ, gateway=gw, recorder=rec, budget=budget, rules=RULES, slot_keywords=kw
    )
    return res, gw, rec


def test_schema_is_valid_json_schema_and_matches_model():
    _, schema = load_prompt()
    Draft202012Validator.check_schema(schema)
    model = WordOutput.model_json_schema()
    assert schema["required"] == sorted(model["required"]) or set(schema["required"]) == set(
        model["required"]
    )
    assert set(schema["properties"]) == set(model["properties"])
    assert schema["additionalProperties"] is False
    assert schema["properties"]["text"]["maxLength"] == model["properties"]["text"]["maxLength"]
    v = Draft202012Validator(schema)
    assert v.is_valid(R["good"]) and not v.is_valid(R["extra_key"])


async def test_good_reply_is_used():
    res, gw, rec = await run([R["good"]])
    assert res.from_ai and res.text == R["good"]["text"] and not rec.rows and len(gw.calls) == 1


async def test_26_words_falls_back_to_standard_wording():
    res, gw, rec = await run([R["words_26"], R["words_26"]])
    assert (res.text, res.from_ai, res.tap_only) == (STD, False, True)
    assert len(gw.calls) == 2  # retried once
    assert rec.rows[0].status == INVALID and "words:26>25" in rec.rows[0].validation_errors[0]
    assert rec.rows[-1].fallback == FALLBACK_TAP_ONLY


async def test_two_questions_falls_back():
    res, _, rec = await run([R["two_questions"]] * 2)
    assert res.text == STD and "not_one_question" in rec.rows[0].validation_errors


@pytest.mark.parametrize("key", ["adds_option", "adds_list"])
async def test_reply_that_adds_an_option_is_rejected(key):
    res, _, rec = await run([R[key]] * 2)
    assert res.text == STD
    assert any(e.startswith("new_option") for e in rec.rows[0].validation_errors)


@pytest.mark.parametrize(
    "key,err",
    [("wrong_slot", "slot_mismatch"), ("new_number", "new_number"), ("banned", "banned_phrase"),
     ("no_question_mark", "not_one_question"), ("extra_key", "schema")],
)  # fmt: skip
async def test_other_checks(key, err):
    res, _, rec = await run([R[key]] * 2)
    assert res.text == STD
    assert any(e.startswith(err) for e in rec.rows[0].validation_errors)


async def test_other_slot_keyword_rejected():
    bad = {"slot": REQ.slot, "text": "Which stream and marks do you expect?"}
    res, _, rec = await run([bad, bad], kw=KW)
    assert res.text == STD and any("other_slot" in e for e in rec.rows[0].validation_errors)


async def test_second_attempt_can_succeed():
    res, gw, rec = await run([R["words_26"], R["good"]])
    assert res.from_ai and len(gw.calls) == 2 and len(rec.rows) == 1 and not res.tap_only


async def test_low_budget_makes_no_call():
    res, gw, rec = await run([], Budget(remaining=5, remaining_applicable_slots=4))
    assert res.text == STD and res.fallback == FALLBACK_STANDARD and not gw.calls
    assert [(r.status, r.fallback) for r in rec.rows] == [(SKIPPED_BUDGET, FALLBACK_STANDARD)]


async def test_kill_switch_makes_no_call():
    res, gw, _ = await run([], Budget(20, 1, ai_enabled=False))
    assert res.text == STD and not gw.calls


async def test_timeout_twice_writes_status_and_tap_only():
    res, gw, rec = await run([GatewayResult("timeout")] * 2)
    assert res.text == STD and res.tap_only and rec.rows[-1].status == "timeout"
    assert rec.rows[-1].fallback == FALLBACK_TAP_ONLY


async def test_no_retry_on_config_error():
    res, gw, rec = await run([GatewayResult("error", retryable=False)])
    assert len(gw.calls) == 1 and res.text == STD and rec.rows[-1].status == "error"


async def test_request_document_has_at_most_two_turns():
    req = WordRequest(
        "s", "st", STD, [], recent_turns=[{"role": "bot", "text": str(i)} for i in range(4)]
    )
    assert len(req.document()["recent_turns"]) == 2
