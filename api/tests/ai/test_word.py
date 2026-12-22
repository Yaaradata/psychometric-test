import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from app.ai import contracts as c
from app.ai.contracts import FALLBACK_STANDARD, FALLBACK_TAP_ONLY
from app.ai.fake import Failure, FakeGateway, fail
from app.ai.jobs.word import WordOutput, WordRequest, WordResult, run_word, validate
from app.ai.prompts import Prompt, load_prompt
from app.ai.types import Budget
from app.safety.guardrails import GuardrailRules

PROMPTS = Path(__file__).resolve().parents[3] / "prompts"
PROMPT: Prompt = load_prompt(PROMPTS, "word", "1.0")
SID = "6f1c2c1e-8a58-4a0a-9e53-0d6f0a1c9b11"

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
    replies: Sequence[Failure | dict[str, Any]],
    budget: Budget = OK_BUDGET,
    kw: Mapping[str, Sequence[str]] | None = None,
    req: WordRequest = REQ,
) -> tuple[WordResult, FakeGateway]:
    gw = FakeGateway().script("word", *replies)
    res = await run_word(
        req, session_id=SID, gateway=gw, prompt=PROMPT, budget=budget, rules=RULES,
        slot_keywords=kw,
    )  # fmt: skip
    return res, gw


def test_schema_is_valid_json_schema_and_matches_model() -> None:
    schema = dict(PROMPT.schema)
    Draft202012Validator.check_schema(schema)
    model = WordOutput.model_json_schema()
    assert set(schema["required"]) == set(model["required"])
    assert set(schema["properties"]) == set(model["properties"])
    assert schema["additionalProperties"] is False
    assert schema["properties"]["text"]["maxLength"] == model["properties"]["text"]["maxLength"]
    v = Draft202012Validator(schema)
    assert v.is_valid(R["good"]) and not v.is_valid(R["extra_key"])


def errors(reply: dict[str, Any], kw: Mapping[str, Sequence[str]] | None = None) -> list[str]:
    return validate(WordOutput.model_validate(reply), REQ, RULES, kw)


async def test_good_reply_is_used() -> None:
    res, gw = await run([R["good"]])
    assert res.from_ai and res.text == R["good"]["text"] and not gw.skips
    assert len(gw.calls) == 1 and gw.calls[0].slot == REQ.slot
    assert gw.calls[0].prompt is PROMPT and gw.calls[0].fallback == FALLBACK_TAP_ONLY


async def test_contractions_are_not_new_options() -> None:
    reply = {"slot": REQ.slot, "text": "What's the score you're expecting in 12th?"}
    assert errors(reply) == []
    res, _ = await run([reply])
    assert res.from_ai


async def test_26_words_is_invalid_and_falls_back_to_standard_wording() -> None:
    assert "words:26>25" in errors(R["words_26"])
    res, gw = await run([R["words_26"]])  # the gateway runs the job check and retries
    assert (res.text, res.from_ai, res.tap_only) == (STD, False, True)
    assert res.fallback == FALLBACK_TAP_ONLY and res.tap_only_reason == c.TAP_AI_FAILURES
    assert len(gw.calls) == 1 and not gw.skips


async def test_two_questions_is_invalid() -> None:
    assert "not_one_question" in errors(R["two_questions"])
    res, _ = await run([R["two_questions"]])
    assert res.text == STD and not res.from_ai


@pytest.mark.parametrize("key", ["adds_option", "adds_list"])
async def test_reply_that_adds_an_option_is_rejected(key: str) -> None:
    assert any(e.startswith("new_option") for e in errors(R[key]))
    res, _ = await run([R[key]])
    assert res.text == STD and not res.from_ai


@pytest.mark.parametrize(
    "key,err",
    [("wrong_slot", "slot_mismatch"), ("new_number", "new_number"), ("banned", "banned_phrase"),
     ("no_question_mark", "not_one_question")],
)  # fmt: skip
async def test_other_checks(key: str, err: str) -> None:
    assert any(e.startswith(err) for e in errors(R[key]))
    res, _ = await run([R[key]])
    assert res.text == STD and not res.from_ai


async def test_extra_key_fails_the_schema() -> None:
    res, _ = await run([R["extra_key"]])  # the gateway's schema check (output model)
    assert res.text == STD and not res.from_ai


async def test_other_slot_keyword_rejected() -> None:
    bad = {"slot": REQ.slot, "text": "Which stream and marks do you expect?"}
    assert any("other_slot" in e for e in errors(bad, KW))
    res, _ = await run([bad], kw=KW)
    assert res.text == STD and not res.from_ai


async def test_low_budget_makes_no_call() -> None:
    res, gw = await run([], Budget(remaining=5, remaining_applicable_slots=4))
    assert res.text == STD and res.fallback == FALLBACK_STANDARD and not gw.calls
    assert not res.tap_only
    assert [(st, fb) for _, st, fb in gw.skips] == [(c.SKIPPED_BUDGET, FALLBACK_STANDARD)]


async def test_kill_switch_makes_no_call_and_goes_tap_only() -> None:
    res, gw = await run([], Budget(20, 1, ai_enabled=False))
    assert res.text == STD and not gw.calls
    assert res.tap_only and res.tap_only_reason == "ai_disabled"
    assert [st for _, st, _ in gw.skips] == [c.SKIPPED_DISABLED]


async def test_timeout_twice_is_tap_only() -> None:
    res, gw = await run([fail("timeout")])
    assert res.text == STD and res.tap_only and res.fallback == FALLBACK_TAP_ONLY
    assert len(gw.calls) == 1


async def test_request_document_has_at_most_two_turns() -> None:
    turns = [{"role": "bot", "text": str(i)} for i in range(4)]
    req = WordRequest("s", "st", STD, [], recent_turns=turns)
    assert len(req.document()["recent_turns"]) == 2
