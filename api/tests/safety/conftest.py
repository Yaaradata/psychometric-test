"""Shared fixtures: the KB sheets on main (`content/wave1/`) and the ported prototype corpus."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.safety import distress

HERE = Path(__file__).parent
KB = HERE.parents[2] / "content" / "wave1"


def read_lines(name: str) -> list[str]:
    # Same reading as the prototype runner: trim the file, split on newlines.
    return (HERE / name).read_text(encoding="utf-8").strip().splitlines()


@pytest.fixture(scope="session")
def terms() -> tuple[distress.DistressTerm, ...]:
    return distress.load_terms_csv(KB / "distress_terms.csv")


@pytest.fixture(scope="session")
def banned() -> tuple[str, ...]:
    with open(KB / "banned_phrases.csv", encoding="utf-8", newline="") as fh:
        return tuple(r["phrase"] for r in csv.DictReader(fh))


@pytest.fixture(scope="session")
def exam_names() -> tuple[str, ...]:
    with open(KB / "entrance_exams.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    # Entrance exams only (kind = exam); marks-based admissions such as TNEA counselling are not
    # exams. Short forms as written in text: "NEET (UG)" -> "NEET", "IBPS PO/MT" -> "IBPS".
    names: list[str] = []
    for r in rows:
        if r["kind"] != "exam":
            continue
        n = r["name"].strip()
        short = n.split(" (")[0].strip()
        first = n.split()[0]
        acronym = first if first.isupper() and len(first) >= 3 else ""
        names += [x for x in (n, short, acronym) if x and x not in names]
    return tuple(names)
