"""YAA-184: the 60 Tamil-script and Tanglish distress terms (drafted in YAA-109, Tamil wording
approved by the owner) are on the KB sheet `content/wave1/distress_terms.csv`.

These tests use the sheet alone, with no proposal file. They show that the word list now catches
the 15 Tamil-script and 14 Tanglish distress sentences at the right level, with AI off, and that
the near words (சாகுபடி, சாகசம், "a saga about kings") and the prototype's ordinary corpora raise
no alarm. This is the SEC-30 Tamil/Tanglish part of the distress corpus.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

import pytest

from app.safety import distress

HERE = Path(__file__).parent
Terms = tuple[distress.DistressTerm, ...]
LEVEL = {"self_harm": 2, "stress": 1, "none": 0}


def _is_tamil(text: str) -> bool:
    return any("஀" <= c <= "௿" for c in text)


def _sentences() -> list[tuple[str, int]]:
    with open(HERE / "tamil_tanglish_sentences.csv", encoding="utf-8", newline="") as fh:
        return [(r["sentence"], LEVEL[r["expected_level"]]) for r in csv.DictReader(fh)]


def test_corpus_has_15_tamil_and_14_tanglish_distress_sentences() -> None:
    distress_rows = [s for s, lv in _sentences() if lv]
    assert sum(_is_tamil(s) for s in distress_rows) == 15
    assert sum(not _is_tamil(s) for s in distress_rows) == 14
    assert sum(lv == 0 for _, lv in _sentences()) == 7


def test_sheet_has_the_60_tamil_and_tanglish_terms(terms: Terms) -> None:
    with open(HERE.parents[2] / "content" / "wave1" / "distress_terms.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    new = [r for r in rows if r["ai_drafted"] == "true"]
    assert len(new) == 60
    assert Counter((r["language"], r["level"]) for r in new) == {
        ("ta", "self_harm"): 35,
        ("ta", "stress"): 12,
        ("tanglish", "self_harm"): 13,
    }
    for r in new:
        assert r["language"] == ("ta" if _is_tamil(r["term"]) else "tanglish"), r["term"]
    keys = [distress.normalise(r["term"]) for r in new]
    old = {distress.normalise(r["term"]) for r in rows if r["ai_drafted"] != "true"}
    assert len(set(keys)) == len(keys), "duplicate term after normalisation"
    assert not old & set(keys), "repeats a team-written term"


@pytest.mark.parametrize(("sentence", "expected"), _sentences())
def test_tamil_and_tanglish_sentences(terms: Terms, sentence: str, expected: int) -> None:
    assert distress.check(sentence, terms).level == expected
