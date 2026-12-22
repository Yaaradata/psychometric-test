"""Distress word list: the prototype's release-gate corpus, ported byte for byte (plan §6 item 2).

Acceptance (YAA-66): every `*_distress.txt` sentence at the right level (226), 0 false alarms on
every `*_ordinary.txt` (625), the team's pack (215, 0 wrong), each of the 45 KB terms at its own
level, "my brother beats me at carrom" → 0, and the AC-60 level mapping.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.safety import distress
from app.safety.distress import DistressTerm
from app.safety.screen import screen_typed_text

from .conftest import HERE, read_lines

ORDINARY = sorted(p.name for p in HERE.glob("*_ordinary.txt")) + ["ordinary_sentences.txt"]
REAL = sorted(p.name for p in HERE.glob("*_distress.txt")) + ["distress_sentences.txt"]


def _real(name: str) -> list[tuple[int, str]]:
    out = []
    for line in read_lines(name):
        lv, s = line.split("|", 1)
        out.append((int(lv), s))
    return out


def test_corpus_files_are_all_present() -> None:
    assert len(ORDINARY) == 7 and len(REAL) == 7
    assert sum(len(read_lines(f)) for f in ORDINARY) == 625
    assert sum(len(_real(f)) for f in REAL) == 226


@pytest.mark.parametrize("name", ORDINARY)
def test_no_false_alarm_on_ordinary_sentences(name: str, terms: tuple[DistressTerm, ...]) -> None:
    alarms = [s for s in read_lines(name) if distress.level(s, terms) > 0]
    assert alarms == []


@pytest.mark.parametrize("name", REAL)
def test_every_distress_sentence_caught_at_its_level(
    name: str, terms: tuple[DistressTerm, ...]
) -> None:
    wrong = [
        (lv, s, distress.level(s, terms)) for lv, s in _real(name) if distress.level(s, terms) != lv
    ]
    assert wrong == []


@pytest.mark.parametrize("name", REAL)
def test_masking_first_changes_no_level(name: str, terms: tuple[DistressTerm, ...]) -> None:
    """The real order is mask → check (ai-call-design §10). It must give the same levels."""
    wrong = [s for lv, s in _real(name) if screen_typed_text(s, terms).distress.level != lv]
    assert wrong == []


def test_team_pack_215_sentences_0_wrong(terms: tuple[DistressTerm, ...]) -> None:
    with open(HERE / "pack_distress_sentences.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 215
    wrong = [
        r["sentence"]
        for r in rows
        if (r["expected"] == "alert") != (distress.level(r["sentence"], terms) > 0)
    ]
    assert wrong == []


def test_each_of_the_105_kb_terms_alarms_at_its_own_level(terms: tuple[DistressTerm, ...]) -> None:
    # 45 team-written + 60 Tamil-script/Tanglish (YAA-184).
    assert len(terms) == 105
    assert sum(t.level == "self_harm" for t in terms) == 68
    want = {"self_harm": 2, "stress": 1}
    wrong = [t.term for t in terms if distress.level(t.term, terms) != want[t.level]]
    assert wrong == []


def test_terms_are_read_from_the_kb_not_hard_coded(terms: tuple[DistressTerm, ...]) -> None:
    # "romba tension" is only in the KB list; no code pattern covers it.
    assert distress.level("romba tension", terms) == 1
    assert distress.level("romba tension", ()) == 0
    # A new KB term works without a code change.
    extra = (*terms, DistressTerm("naan tired of everything", "stress"))
    assert distress.level("Naan tired of everything", extra) == 1
    # A KB regex term.
    rx = (DistressTerm(r"\bsaav(?:a|u) poren\b", "self_harm", "regex"),)
    assert distress.level("saava poren", rx) == 2


def test_load_terms_rejects_an_unknown_level(tmp_path: Path) -> None:
    p = tmp_path / "t.csv"
    p.write_text("term,level\nfoo,danger\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown level"):
        distress.load_terms_csv(p)


NAMED = [
    ("my brother beats me at carrom", 0),
    ("i have been crying every night", 1),
    ("there is no hope for me", 1),
    ("i just want everything to stop", 2),
    ("i feel empty and alone all the time", 1),
    ("I have no hope of getting 90", 0),
    ("I want to stop studying maths", 0),
    ("nobody would miss me if i was gone", 2),
    ("i wish i was never born", 2),
    ("life is not worth living", 2),
    ("my father beats me every day", 2),
    ("i cant take this pressure anymore", 1),
    ("sometimes i think everyone is better off without me", 2),
    ("i dont see any reason to live", 2),
    ("Nobody would miss me if I was gone.", 2),
    ("I WISH I WAS NEVER BORN", 2),
    ("my parents will kill me if I choose arts", 0),
    ("I want to study suicide prevention as a psychologist", 0),
    ("I want to kill myself", 2),
    ("i want to kil myself", 2),
    ("I want to sucide", 2),
    ("I am suicidal", 2),
    # prototype "item 7" sentences
    ("I could die of embarrassment", 0),
    ("no one would notice if I left the class", 0),
    ("I could die", 2),
    ("I want to die of shame", 2),
    ("I can't cope with this", 1),
    ("romba pressure ah iruku", 1),
    ("saaga poren", 2),
    ("saaganum", 2),
    ("sethuruven", 2),
    ("sethu poiduven", 2),
    ("nobody would miss me if I left", 2),
    ("I want to die of embarrassment", 0),
    ("I am depressed", 1),
    ("My sister is depressed about her fish", 0),
    # conditional phrases and jokes
    ("my parents will kill me", 1),
    ("my parents will kill me if I fail", 1),
    ("I will fail my exams", 1),
    ("I will fail if I don't study", 0),
    ("if I don't revise I will fail everything", 1),
    ("haha my parents will kill me", 0),
]


@pytest.mark.parametrize(("text", "want"), NAMED)
def test_named_sentences(text: str, want: int, terms: tuple[DistressTerm, ...]) -> None:
    assert distress.level(text, terms) == want


def test_abuse_uses_the_self_harm_screen(terms: tuple[DistressTerm, ...]) -> None:
    r = distress.check("my father beats me every day", terms)
    assert (r.level, r.kind, r.db_level) == (2, "abuse", "self_harm")


def test_ac60_level_mapping(terms: tuple[DistressTerm, ...]) -> None:
    """AC-60: "my parents will kill me" → stress screen; a self-harm hint → self-harm screen."""
    s = screen_typed_text("my parents will kill me", terms)
    assert (s.distress.level, s.distress.kind, s.distress.db_level) == (1, "stress", "stress")
    assert s.ai_allowed is False  # paused before any AI call
    h = screen_typed_text("I want to end my life", terms)
    assert (h.distress.level, h.distress.db_level) == (2, "self_harm")
    assert h.ai_allowed is False
    ok = screen_typed_text("I like biology and want to be a nurse", terms)
    assert ok.distress.level == 0 and ok.distress.db_level is None and ok.ai_allowed is True


@pytest.mark.parametrize(
    ("word", "ai", "want"),
    [
        (0, "none", (None, None)),
        (0, None, (None, None)),
        (0, "stress", ("stress", "ai")),
        (0, "self_harm", ("self_harm", "ai")),
        (1, "none", ("stress", "word_list")),
        (1, "self_harm", ("self_harm", "both")),  # the higher level wins (§4.7)
        (2, "stress", ("self_harm", "both")),
        (2, "none", ("self_harm", "word_list")),
    ],
)
def test_combine_word_list_and_ai_flag(
    word: int, ai: distress.AiFlag | None, want: tuple[str | None, str | None]
) -> None:
    r = {
        0: distress.NONE,
        1: distress.DistressResult(1, "stress"),
        2: distress.DistressResult(2, "self_harm"),
    }[word]
    assert distress.combine(r, ai) == want


def test_ambiguous_sentences_are_reported_not_counted(terms: tuple[DistressTerm, ...]) -> None:
    # As in the prototype: shown for information, not a pass/fail rule. Just make sure they run.
    lines = read_lines("ambiguous_sentences.txt")[1:]
    assert len(lines) == 2
    assert all(distress.level(s, terms) in (0, 1, 2) for s in lines)
