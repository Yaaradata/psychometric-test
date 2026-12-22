"""The 30 quiz items and tie-breaker statements, in KB `display_order` (the mixed order).

Read from the two CSVs next to this file (copies of prototype/data, which the persona fixtures
use; tests/test_quiz_content.py checks they still match). The interest_items and tie_breakers
sheets are not in the KB loader yet, so this is the single source until they are.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.quiz.engine import AREAS, Item

QUIZ_VERSION = 1
_DIR = Path(__file__).parent / "content"

OPTION_CODES = {
    "Love it": "love", "Okay": "okay", "Not for me": "not_for_me", "Never tried": "never_tried",
    "Strong": "strong", "Average": "average", "Not yet": "not_yet",
    "Yes": "yes", "Not sure": "not_sure", "No": "no",
}  # fmt: skip
TIE_QUESTION = "This weekend, which would you rather do?"


@dataclass(frozen=True)
class QuizItem:
    item_id: str
    kind: str  # activity | strength
    area: str
    text: str
    options: tuple[tuple[str, str], ...]  # (code, label)

    @property
    def engine(self) -> Item:
        return Item(self.item_id, self.kind, self.area)  # type: ignore[arg-type]


@dataclass(frozen=True)
class QuizContent:
    items: tuple[QuizItem, ...]
    tie_statements: dict[str, str]


@lru_cache(maxsize=1)
def load_content() -> QuizContent:
    with (_DIR / "interest_items.csv").open(encoding="utf-8", newline="") as f:
        rows = sorted(csv.DictReader(f), key=lambda r: int(r["display_order"]))
    items = tuple(
        QuizItem(
            r["item_id"],
            r["kind"],
            r["area_code"],
            r["text"],
            tuple((OPTION_CODES[o], o) for o in r["options"].split("|")),
        )  # fmt: skip
        for r in rows
    )
    with (_DIR / "tie_breakers.csv").open(encoding="utf-8", newline="") as f:
        ties = {r["area_code"]: r["tie_breaker_statement"] for r in csv.DictReader(f)}
    activity = [i for i in items if i.kind == "activity"]
    if len(items) != 30 or len(activity) != 20 or set(ties) != set(AREAS):
        raise RuntimeError("quiz content is not the 30 items and 10 tie-breakers")
    return QuizContent(items, ties)
