"""YAA-109: the proposed Tamil-script and Tanglish-misspelling distress terms
(`docs/security/distress_terms_proposed_ta.csv`) work with the matcher as it is.

YAA-184 added the first 60 proposed rows to the KB sheet (`content/wave1/distress_terms.csv`);
`test_tamil_terms.py` tests them from the sheet alone. A proposal row that is already on the
sheet must match it (same level and language). The rest are still a proposal: these tests show
that, once added, they catch what they should and raise no new false alarm.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.safety import distress

HERE = Path(__file__).parent
SEC = HERE.parents[2] / "docs" / "security"
KB = HERE.parents[2] / "content" / "wave1"
Terms = tuple[distress.DistressTerm, ...]
LEVEL = {"self_harm": 2, "stress": 1, "none": 0}


def _rows(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _sentences() -> list[tuple[str, int]]:
    rows = _rows(SEC / "distress_sentences_proposed_ta.csv")
    return [(r["sentence"], LEVEL[r["expected_level"]]) for r in rows]


@pytest.fixture(scope="module")
def proposed() -> Terms:
    return distress.load_terms_csv(SEC / "distress_terms_proposed_ta.csv")


@pytest.fixture(scope="module")
def combined(terms: Terms, proposed: Terms) -> Terms:
    on_sheet = {distress.normalise(t.term) for t in terms}
    return tuple(terms) + tuple(t for t in proposed if distress.normalise(t.term) not in on_sheet)


def test_proposal_rows_are_well_formed() -> None:
    rows = _rows(SEC / "distress_terms_proposed_ta.csv")
    sheet = {distress.normalise(r["term"]): r for r in _rows(KB / "distress_terms.csv")}
    keys = [distress.normalise(r["term"]) for r in rows]
    assert rows and len(set(keys)) == len(keys), "duplicate term after normalisation"
    for k, r in zip(keys, rows, strict=True):
        tamil = any("஀" <= c <= "௿" for c in r["term"])
        assert r["language"] == ("ta" if tamil else "tanglish"), r["term"]
        assert (r["status"], r["ai_drafted"]) == ("draft", "true"), r["term"]
        if k in sheet:  # landed (YAA-184): the sheet must agree with the proposal
            assert (sheet[k]["level"], sheet[k]["language"]) == (r["level"], r["language"]), k


def test_each_proposed_term_catches_itself(combined: Terms, proposed: Terms) -> None:
    for t in proposed:
        assert distress.check(t.term, combined).level == LEVEL[t.level], t.term


@pytest.mark.parametrize(("sentence", "expected"), _sentences())
def test_proposed_sentences(combined: Terms, sentence: str, expected: int) -> None:
    assert distress.check(sentence, combined).level == expected


def test_no_new_false_alarms_on_ordinary_corpora(terms: Terms, combined: Terms) -> None:
    files = sorted(HERE.glob("*ordinary*.txt"))
    assert files
    for f in files:
        for s in f.read_text(encoding="utf-8").strip().splitlines():
            assert distress.check(s, combined).level == distress.check(s, terms).level, (f.name, s)
