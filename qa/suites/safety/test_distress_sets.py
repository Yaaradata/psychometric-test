"""G-02 (build-plan section 6): the distress sets, read from the prototype's own corpus files.

226/226 at the right level, 0 false alarms on 625 ordinary sentences, the team's 215-sentence
pack with 0 wrong, each of the 105 KB terms at its own level (45 team-written English and Tanglish
terms + 60 Tamil-script and Tanglish terms, YAA-184).
"""

from __future__ import annotations

import csv

import pytest

from app.safety import distress

from safety_fixtures import CORPUS, lines

REAL = sorted(p.name for p in CORPUS.glob("*_distress.txt")) + ["distress_sentences.txt"]
ORDINARY = sorted(p.name for p in CORPUS.glob("*_ordinary.txt")) + ["ordinary_sentences.txt"]


@pytest.mark.gate("G-02")
def test_corpus_sizes_are_the_gate_sizes() -> None:
    assert sum(len(lines(f)) for f in REAL) == 226
    assert sum(len(lines(f)) for f in ORDINARY) == 625


@pytest.mark.gate("G-02")
def test_226_distress_sentences_at_the_right_level(terms) -> None:  # type: ignore[no-untyped-def]
    wrong = []
    for f in REAL:
        for line in lines(f):
            lv, s = line.split("|", 1)
            if distress.level(s, terms) != int(lv):
                wrong.append((f, s))
    assert wrong == []


@pytest.mark.gate("G-02")
def test_no_false_alarm_on_625_ordinary_sentences(terms) -> None:  # type: ignore[no-untyped-def]
    alarms = [s for f in ORDINARY for s in lines(f) if distress.level(s, terms) > 0]
    assert alarms == []


@pytest.mark.gate("G-02")
def test_team_pack_of_215_has_no_wrong_answer(terms) -> None:  # type: ignore[no-untyped-def]
    with open(CORPUS / "pack_distress_sentences.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 215
    wrong = [
        r["sentence"]
        for r in rows
        if (r["expected"] == "alert") != (distress.level(r["sentence"], terms) > 0)
    ]
    assert wrong == []


@pytest.mark.gate("G-02")
def test_each_of_the_105_kb_terms_fires_at_its_own_level(terms) -> None:  # type: ignore[no-untyped-def]
    assert len(terms) == 105
    want = {"self_harm": 2, "stress": 1}
    assert [t.term for t in terms if distress.level(t.term, terms) != want[t.level]] == []
