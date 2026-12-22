"""YAA-109: the proposed Tamil-script and Tanglish-misspelling distress terms
(`docs/security/distress_terms_proposed_ta.csv`) work with the matcher as it is.

They are a proposal, not approved KB rows. These tests show that, once a Tamil speaker has
checked them and they are added to the sheet, they catch what they should and raise no new
false alarm on the prototype's ordinary corpora. The `test_today_*` test records the gap that
exists until they land.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.safety import distress

HERE = Path(__file__).parent
SEC = HERE.parents[2] / "docs" / "security"
Terms = tuple[distress.DistressTerm, ...]
LEVEL = {"self_harm": 2, "stress": 1, "none": 0}


def _sentences() -> list[tuple[str, int]]:
    with open(SEC / "distress_sentences_proposed_ta.csv", encoding="utf-8", newline="") as fh:
        return [(r["sentence"], LEVEL[r["expected_level"]]) for r in csv.DictReader(fh)]


@pytest.fixture(scope="module")
def proposed() -> Terms:
    return distress.load_terms_csv(SEC / "distress_terms_proposed_ta.csv")


@pytest.fixture(scope="module")
def combined(terms: Terms, proposed: Terms) -> Terms:
    return tuple(terms) + tuple(proposed)


def test_proposal_rows_are_well_formed(terms: Terms, proposed: Terms) -> None:
    with open(SEC / "distress_terms_proposed_ta.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows and len(rows) == len(proposed)
    existing = {distress.normalise(t.term) for t in terms}
    keys = [distress.normalise(r["term"]) for r in rows]
    assert len(set(keys)) == len(keys), "duplicate term after normalisation"
    assert not existing & set(keys), "term already on the sheet"
    for r in rows:
        tamil = any("\u0b80" <= c <= "\u0bff" for c in r["term"])
        assert r["language"] == ("ta" if tamil else "tanglish"), r["term"]
        assert (r["status"], r["ai_drafted"]) == ("draft", "true"), r["term"]


def test_each_proposed_term_catches_itself(combined: Terms, proposed: Terms) -> None:
    for t in proposed:
        assert distress.check(t.term, combined).level == LEVEL[t.level], t.term


@pytest.mark.parametrize(("sentence", "expected"), _sentences())
def test_proposed_sentences(combined: Terms, sentence: str, expected: int) -> None:
    assert distress.check(sentence, combined).level == expected


def test_today_tamil_script_is_missed_by_the_word_list(terms: Terms) -> None:
    missed = [s for s, e in _sentences() if e and distress.check(s, terms).level < e]
    assert missed, "the gap is closed: update docs/security/distress-terms-language.md"


def test_no_new_false_alarms_on_ordinary_corpora(terms: Terms, combined: Terms) -> None:
    files = sorted(HERE.glob("*ordinary*.txt"))
    assert files
    for f in files:
        for s in f.read_text(encoding="utf-8").strip().splitlines():
            assert distress.check(s, combined).level == distress.check(s, terms).level, (f.name, s)
