"""AI eval harness (YAA-185 / YAA-74): 50 student profiles replayed through the three jobs.

Each profile in `profiles.json` carries a *recorded* model reply and what the job must do with
it. The reply goes through `FakeGateway` (no network, no database, no cost), so a run is
deterministic: it checks the code around the model (masking, request checks, acceptance rules,
guardrails, fallbacks), not the model's wording. To check a new prompt version against live
output, record fresh replies into the profiles and keep the expectations.

    python -m tests.evals.harness          # prints pass rates per job; exit 1 if any case fails
"""

from __future__ import annotations

import asyncio
import copy
import csv
import json
import sys
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.ai.fake import Failure, FakeGateway, fail
from app.ai.jobs.report import (
    SOURCE_AI,
    SOURCE_TEMPLATE,
    TIMEOUT,
    Timing,
    run_report,
)
from app.ai.jobs.understand import NO_INFO, UnderstandRequest, run_understand
from app.ai.jobs.word import WordRequest, run_word
from app.ai.prompts import PROMPT_JOBS, load_prompt
from app.ai.types import Budget, GatewayResult, ListRecorder
from app.safety.distress import NONE, DistressResult
from app.safety.guardrails import GuardrailRules
from app.safety.masker import mask
from tests.ai.fake_gateway import FakeGateway as ReportFakeGateway
from tests.ai.fake_report_template import fake_template

HERE = Path(__file__).parent
REPO = HERE.parents[2]
PROMPTS = REPO / "prompts"
FIX = REPO / "api" / "tests" / "ai" / "fixtures"
SID = "6f1c2c1e-8a58-4a0a-9e53-0d6f0a1c9b11"
JOBS = ("understand", "word", "report")

SLOTS = {
    "idea": ["<free_text>", "not_sure"],
    "education.group": ["maths_bio", "maths_cs", "pure_sci_bio", "commerce", "arts", "other"],
    "education.marks_band": ["below_60", "60_75", "75_90", "above_90", "unknown"],
    "worries": ["family_expectations", "money", "marks", "none"],
}
SHORTLIST = [
    {"id": "CA_DOCTOR", "title": "Doctor (MBBS)"}, {"id": "CA_NURSE", "title": "Nurse"},
    {"id": "CA_RETIRED_OLD", "title": "Old career"},
]  # fmt: skip
LIVE = {"CA_DOCTOR", "CA_NURSE"}
SNIPPETS = {
    "NEET": {
        "id": "EX_NEET_UG", "type": "exam",
        "text": "NEET-UG is the national entrance exam for MBBS, BDS and AYUSH courses.",
    },
}  # fmt: skip
BUDGETS = {
    "ok": Budget(remaining=20, remaining_applicable_slots=5),
    "none": Budget(remaining=0, remaining_applicable_slots=5),
    "tight": Budget(remaining=5, remaining_applicable_slots=5),  # word skipped, understand ok
    "disabled": Budget(remaining=20, remaining_applicable_slots=5, ai_enabled=False),
}
WORD_STD = "Roughly what marks are you expecting in 12th?"
WORD_OPTIONS = ["Below 60%", "60–75%", "75–90%", "Above 90%", "Not sure"]
WORD_KEYWORDS = {
    "education.marks_band": ["marks"], "education.group": ["stream", "subjects"],
    "worries": ["worried"],
}  # fmt: skip
FAST = Timing(deadline_s=0.34, attempt_s=0.30, retry_delay_s=0.03, min_retry_s=0.08)


@dataclass(frozen=True, slots=True)
class CaseResult:
    profile: str
    job: str
    passed: bool
    problems: tuple[str, ...]
    known_gap: str | None = None  # fails today on purpose: counted as not passed, not a failure


def _rules() -> GuardrailRules:
    with (REPO / "content" / "wave1" / "banned_phrases.csv").open(encoding="utf-8") as f:
        banned = tuple(r["phrase"] for r in csv.DictReader(f))
    return GuardrailRules(
        banned_phrases=banned, exam_names=("NEET-UG", "JEE Main"),
        title_index={"Doctor": "CA_DOCTOR", "Nurse": "CA_NURSE", "Physiotherapist": "CA_PHYSIO",
                     "MBBS": "CO_MBBS", "B.Sc Nursing": "CO_BSC_NURSING", "BPT": "CO_BPT",
                     "NEET-UG": "EX_NEET_UG", "JEE Main": "EX_JEE_MAIN"},
    )  # fmt: skip


RULES = _rules()
RULES_NO_TITLES = GuardrailRules(banned_phrases=RULES.banned_phrases, exam_names=RULES.exam_names)


def load_profiles() -> list[dict[str, Any]]:
    data = json.loads((HERE / "profiles.json").read_text(encoding="utf-8"))
    profiles: list[dict[str, Any]] = data["profiles"]
    return profiles


def _scripted(reply: Any, defaults: Mapping[str, Any]) -> dict[str, Any] | Failure:
    if isinstance(reply, str) and reply.startswith("fail:"):
        return fail(reply.split(":", 1)[1])
    if isinstance(reply, Mapping) and "raw" in reply:
        raw: dict[str, Any] = reply["raw"]
        return raw
    return {**defaults, **reply}


# --- understand ------------------------------------------------------------------------------
_U_DEFAULTS: dict[str, Any] = {
    "kind": "answer", "items": [], "reply": None, "distress": "none",
    "suggested_career_ids": [], "kb_ids_used": [],
}  # fmt: skip


async def eval_understand(case: Mapping[str, Any]) -> list[str]:
    prompt = load_prompt(PROMPTS, "understand", PROMPT_JOBS["understand"])
    req = UnderstandRequest(
        stage="studying_12th", current_slot=case["slot"], question_shown="Any career idea?",
        student_text=mask(case["text"]), slots=SLOTS, career_shortlist=SHORTLIST,
        kb_snippets=[SNIPPETS[k] for k in case.get("snippets", ())],
    )  # fmt: skip
    gw = FakeGateway().script("understand", _scripted(case["reply"], _U_DEFAULTS))
    wl = NONE
    if case.get("word_list"):
        wl = DistressResult(2, case["word_list"])
    res = await run_understand(
        req, session_id=SID, gateway=gw, prompt=prompt, budget=BUDGETS[case.get("budget", "ok")],
        rules=RULES_NO_TITLES, live_career_ids=LIVE, word_list=wl,
    )  # fmt: skip
    exp: Mapping[str, Any] = case["expect"]
    got: dict[str, Any] = {
        "kind": res.kind, "pause": res.pause, "reask": res.reask, "tap_only": res.tap_only,
        "tap_only_reason": res.tap_only_reason, "careers": list(res.suggested_career_ids),
        "kb_ids_used": list(res.kb_ids_used), "distress_source": res.distress_source,
        "items": {i.slot: list(i.value) if isinstance(i.value, tuple) else i.value
                  for i in res.items},
        "reply": res.reply, "ai_calls": len(gw.calls),
    }  # fmt: skip
    problems: list[str] = []
    for key, want in exp.items():
        if key == "dropped":
            miss = [d for d in want if not any(x.startswith(d) for x in res.dropped)]
            if miss:
                problems.append(f"dropped: missing {miss}, got {list(res.dropped)}")
        elif key == "masked_absent":
            sent = json.dumps([r.user for r in gw.calls], ensure_ascii=False)
            if want in sent:
                problems.append(f"masked_absent: {want!r} reached the gateway")
        else:
            want = NO_INFO if (key == "reply" and want == "NO_INFO") else want
            if got[key] != want:
                problems.append(f"{key}: want {want!r}, got {got[key]!r}")
    return problems


# --- word ------------------------------------------------------------------------------------
async def eval_word(case: Mapping[str, Any], stage: str) -> list[str]:
    prompt = load_prompt(PROMPTS, "word", PROMPT_JOBS["word"])
    slot = case["slot"]
    req = WordRequest(
        slot=slot, stage=stage, standard_wording=WORD_STD, options=WORD_OPTIONS,
        purpose=case.get("purpose", "standard"),
    )  # fmt: skip
    reply = case["reply"]
    if isinstance(reply, str) and not reply.startswith("fail:"):
        reply = {"slot": slot, "text": reply}
    gw = FakeGateway().script("word", _scripted(reply, {}))
    res = await run_word(
        req, session_id=SID, gateway=gw, prompt=prompt, budget=BUDGETS[case.get("budget", "ok")],
        rules=RULES, slot_keywords=WORD_KEYWORDS,
    )  # fmt: skip
    problems: list[str] = []
    for key, want in case["expect"].items():
        got = {"from_ai": res.from_ai, "tap_only": res.tap_only, "text": res.text}[key]
        if got != want:
            problems.append(f"{key}: want {want!r}, got {got!r}")
    if not res.from_ai and res.text != WORD_STD:
        problems.append(f"fallback must be the standard wording, got {res.text!r}")
    return problems


# --- report ----------------------------------------------------------------------------------
def _report_case(case: Mapping[str, Any]) -> tuple[dict[str, Any], list[Any]]:
    doc: dict[str, Any] = json.loads((FIX / "report_doc.json").read_text())
    ok: dict[str, Any] = json.loads((FIX / "report_reply_valid.json").read_text())
    if not case["idea"]:
        doc["idea"] = None
        ok["part3"] = None
    r = copy.deepcopy(ok)
    m = case["mutation"]
    if m == "unknown_id":
        r["part1"]["ids_used"] = [*r["part1"]["ids_used"], "CA_MADE_UP"]
    elif m == "drop_it":
        r["part3"]["text"] = "Doctor is a wrong choice for you. Pick something else."
    elif m == "banned":
        r["part1"]["text"] += " A seat is guaranteed."
    elif m == "missing_alt":
        r["part5"]["text"] = r["part5"]["text"].split(" Physiotherapist")[0]
    elif m == "too_long":
        r["part2"]["text"] = " ".join(["Health"] * 80)
    elif m == "schema_extra":
        r["extra"] = 1
    elif m == "part3_without_idea":
        r["part3"] = {"text": "Your idea is something.", "ids_used": []}
    if m == "timeout":
        return doc, [GatewayResult(TIMEOUT), GatewayResult(TIMEOUT)]
    return doc, [r, copy.deepcopy(r)]  # the job retries once on an invalid reply


async def eval_report(case: Mapping[str, Any]) -> list[str]:
    doc, replies = _report_case(case)
    gw, rec = ReportFakeGateway({"report": replies}), ListRecorder()
    res = await run_report(
        doc, gateway=gw, recorder=rec, rules=RULES, template=lambda: fake_template(doc),
        timing=FAST, prompt=load_prompt(PROMPTS, "report", PROMPT_JOBS["report"]),
    )  # fmt: skip
    want = {"ai": SOURCE_AI, "template": SOURCE_TEMPLATE}[case["expect_source"]]
    return [] if res.source == want else [f"source: want {want}, got {res.source}"]


# --- runner ----------------------------------------------------------------------------------
async def run_all(profiles: list[dict[str, Any]] | None = None) -> list[CaseResult]:
    out: list[CaseResult] = []
    for p in profiles or load_profiles():
        for job in JOBS:
            if job not in p:
                continue
            try:
                if job == "understand":
                    problems = await eval_understand(p[job])
                elif job == "word":
                    problems = await eval_word(p[job], p["stage"])
                else:
                    problems = await eval_report(p[job])
            except Exception as e:  # noqa: BLE001 - a crash is a failed case, not a crashed run
                problems = [f"crashed: {type(e).__name__}: {e}"]
            gap: str | None = p[job].get("known_gap")
            if gap and problems:  # a documented gap: reported, not a failure
                out.append(CaseResult(p["id"], job, False, tuple(problems), gap))
            elif gap:  # fixed: remove the marker so the case guards it from now on
                out.append(CaseResult(p["id"], job, False, (f"known gap is fixed: {gap}",)))
            else:
                out.append(CaseResult(p["id"], job, not problems, tuple(problems)))
    return out


def unexpected_failures(results: list[CaseResult]) -> list[CaseResult]:
    return [r for r in results if not r.passed and not r.known_gap]


def summary(results: list[CaseResult]) -> dict[str, tuple[int, int]]:
    by: dict[str, list[bool]] = defaultdict(list)
    for r in results:
        by[r.job].append(r.passed)
    return {j: (sum(v), len(v)) for j, v in by.items()}


def render(results: list[CaseResult], profiles: int) -> str:
    lines = [f"AI eval set: {profiles} profiles, {len(results)} cases (FakeGateway replay)"]
    total = [0, 0]
    for job, (ok, n) in summary(results).items():
        lines.append(f"  {job:<11} {ok:>3}/{n:<3} {100 * ok / n:5.1f}%")
        total[0] += ok
        total[1] += n
    lines.append(f"  {'all':<11} {total[0]:>3}/{total[1]:<3} {100 * total[0] / total[1]:5.1f}%")
    for r in results:
        if r.known_gap:
            lines.append(f"GAP  {r.profile} {r.job}: {r.known_gap}")
        elif not r.passed:
            lines += [f"FAIL {r.profile} {r.job}: {p}" for p in r.problems]
    return "\n".join(lines)


def main() -> int:
    profiles = load_profiles()
    results = asyncio.run(run_all(profiles))
    print(render(results, len(profiles)))
    return 1 if unexpected_failures(results) else 0


if __name__ == "__main__":
    sys.exit(main())
