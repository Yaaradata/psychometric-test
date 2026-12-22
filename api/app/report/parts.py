"""The report's part names and the `Part` shape, in a neutral module (no AI import).

The AI `report` job (AI5, `app.ai.jobs.report`) and the template filler both use these. The
output schema in `prompts/report/v1.0/schema.json` has the same shape: `{text, ids_used[]}`.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

PARTS = ("part1", "part2", "part3", "part4", "part5", "part6", "part7", "semester_plan")
SOURCE_AI, SOURCE_TEMPLATE = "ai", "template"  # report.source
TOTAL_WORDS = 450  # parts 1-7 (spec 8.1), template report only
NUDGE_MIN_UNKNOWN = 4  # FR-49

# Spec 8.1 word budgets. They shape the template report only: the AI report has no word limit.
WORD_BUDGETS = {
    "part1": 45,
    "part2": 50,
    "part3": 60,
    "part4": 130,
    "part5": 80,
    "part6": 50,
    "part7": 40,
    "semester_plan": 60,
}

# Student-facing part headings (spec 8.1). Fixed UI text, not KB content.
TITLES = {
    "part1": "About you",
    "part2": "What you enjoy",
    "part3": "Your idea, checked",
    "part4": "Your main pathway",
    "part5": "Two other pathways",
    "part6": "Your next 3 months",
    "part7": "Talk it over",
    "semester_plan": "Your semester plan",
}


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=4000)
    ids_used: list[str]
