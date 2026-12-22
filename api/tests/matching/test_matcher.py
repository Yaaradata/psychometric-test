"""Career matcher (YAA-65): exact, fuzzy, longest-name-wins, AI IDs only if live, unmatched log."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.matching import MAX_IDS, Alias, CareerMatcher
from tests.matching.fakes import FakeMatchStore

WAVE1 = Path(__file__).resolve().parents[3] / "content" / "wave1"


def _wave1_store() -> FakeMatchStore:
    """The real wave-1 titles and aliases, all treated as live."""
    with (WAVE1 / "careers.csv").open(newline="", encoding="utf-8") as f:
        careers = {r["career_id"]: r["title"] for r in csv.DictReader(f)}
    aliases: list[Alias] = []
    with (WAVE1 / "career_aliases.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ids = r["maps_to_career_ids"].split("|")
            ranks = [int(x) for x in r["ranks"].split("|")] if r["ranks"].strip() else None
            if ranks and len(ranks) == len(ids):
                ids = [i for _, i in sorted(zip(ranks, ids, strict=True))]
            aliases.append(Alias(r["alias_text"], tuple(ids)))
    return FakeMatchStore(careers, aliases)


@pytest.fixture
def store() -> FakeMatchStore:
    return _wave1_store()


@pytest.fixture
def matcher(store: FakeMatchStore) -> CareerMatcher:
    return CareerMatcher(store)


@pytest.mark.parametrize(
    "idea",
    [
        "engineer",
        "teacher",
        "police",
        "army",
        "collector",
        "vet",
        "IPS",
        "farmer",
        "government job",
    ],
)
async def test_common_ideas_find_a_real_career(
    matcher: CareerMatcher, store: FakeMatchStore, idea: str
) -> None:
    r = await matcher.match(idea)
    assert r.matched and r.kind in ("exact", "fuzzy")
    assert len(r.career_ids) <= MAX_IDS
    assert all(i in store.careers for i in r.career_ids)
    assert store.unmatched == []


async def test_veterinary_doctor_is_vet_not_doctor(matcher: CareerMatcher) -> None:
    r = await matcher.find("I want to be a veterinary doctor")
    assert r.career_ids == ("CA_VET",)
    assert r.kind == "exact"


async def test_plain_doctor_still_doctor(matcher: CareerMatcher) -> None:
    assert (await matcher.find("doctor")).career_ids == ("CA_DOCTOR",)


async def test_typo_falls_back_to_trigram(matcher: CareerMatcher) -> None:
    r = await matcher.find("i want to be a veterinarain")
    assert r.kind == "fuzzy"
    assert r.career_ids[0] == "CA_VET"


async def test_youtuber_gives_alias_choices_in_rank_order(
    matcher: CareerMatcher, store: FakeMatchStore
) -> None:
    r = await matcher.match("YouTuber")
    alias = next(a for a in store.aliases if a.text == "YouTuber")
    assert r.kind == "exact"
    assert 2 <= len(r.career_ids) <= 3
    assert r.career_ids == alias.career_ids[:MAX_IDS]


async def test_space_pirate_logs_one_row_without_session_id(
    matcher: CareerMatcher, store: FakeMatchStore
) -> None:
    r = await matcher.match("space pirate", stage="studying_12th", group="pure_sci_bio")
    assert not r.matched and r.kind == "none"
    assert store.unmatched == [
        {"idea_text_masked": "space pirate", "stage": "studying_12th", "group_code": "pure_sci_bio"}
    ]
    assert not any("session" in k for k in store.unmatched[0])


async def test_unmatched_log_is_masked(matcher: CareerMatcher, store: FakeMatchStore) -> None:
    await matcher.match("space pirate, call me on 9876543210")
    (row,) = store.unmatched
    assert "9876543210" not in str(row["idea_text_masked"])


async def test_matched_idea_writes_no_log(matcher: CareerMatcher, store: FakeMatchStore) -> None:
    await matcher.match("farmer")
    assert store.unmatched == []


async def test_non_live_ai_suggestion_is_dropped(matcher: CareerMatcher) -> None:
    r = await matcher.accept_suggested(["CA_NOT_LIVE", "CA_VET", "CA_VET"])
    assert r.career_ids == ("CA_VET",) and r.kind == "ai"


async def test_ai_suggestion_must_be_on_the_shortlist(matcher: CareerMatcher) -> None:
    r = await matcher.accept_suggested(["CA_VET", "CA_DOCTOR"], shortlist=["CA_DOCTOR"])
    assert r.career_ids == ("CA_DOCTOR",)


async def test_only_non_live_ai_ids_means_unmatched_and_logged(
    matcher: CareerMatcher, store: FakeMatchStore
) -> None:
    r = await matcher.match("space pirate", suggested_ids=["CA_GHOST"])
    assert not r.matched
    assert len(store.unmatched) == 1


async def test_ai_ids_used_only_when_code_finds_nothing(matcher: CareerMatcher) -> None:
    r = await matcher.match("space pirate", suggested_ids=["CA_VET"])
    assert (r.career_ids, r.kind) == (("CA_VET",), "ai")
    r2 = await matcher.match("farmer", suggested_ids=["CA_VET"])
    assert r2.kind == "exact" and "CA_VET" not in r2.career_ids


async def test_results_never_exceed_three(matcher: CareerMatcher, store: FakeMatchStore) -> None:
    r = await matcher.accept_suggested([f"CA_{i}" for i in range(10)] + list(store.careers))
    assert len(r.career_ids) <= MAX_IDS
    for idea in ("engineer", "government job", "content creator", "doctor", "mechanic"):
        assert len((await matcher.find(idea)).career_ids) <= MAX_IDS


async def test_equal_length_names_are_ordered_by_title_not_id() -> None:
    # Ids deliberately sort the opposite way to titles.
    careers = {"A9": "Zoologist", "B1": "Architect", "C5": "Mason"}
    aliases = [Alias("pet work", ("A9",)), Alias("pet care", ("C5",)), Alias("pet jobs", ("B1",))]
    s = FakeMatchStore(careers, aliases)
    r = await CareerMatcher(s).find("pet work pet care pet jobs")
    assert r.career_ids == ("B1", "C5", "A9")  # Architect, Mason, Zoologist


async def test_alias_to_non_live_career_is_ignored() -> None:
    s = FakeMatchStore({"CA_A": "Alpha"}, [Alias("gamer", ("CA_GONE", "CA_A"))])
    assert (await CareerMatcher(s).find("gamer")).career_ids == ("CA_A",)
    s2 = FakeMatchStore({"CA_A": "Alpha"}, [Alias("gamer", ("CA_GONE",))])
    assert not (await CareerMatcher(s2).find("gamer")).matched


async def test_empty_and_symbol_only_ideas_are_unmatched(
    matcher: CareerMatcher, store: FakeMatchStore
) -> None:
    for idea in ("", "   ", "???"):
        assert not (await matcher.find(idea)).matched


async def test_fuzzy_returns_top_three_by_score_then_title() -> None:
    from tests.matching.fakes import similarity

    careers = {
        "Z1": "Mechanical engineer",
        "Z2": "Mechanical engineering lead",
        "Z3": "Mechanic engineer",
        "Z4": "Electrician",
    }
    s = FakeMatchStore(
        careers, [Alias("mechanical engineer", ("Z1",))]
    )  # same career again: no repeat
    q = "mechanical enginer"
    scores = {c: similarity(t.casefold(), q) for c, t in careers.items()}
    passing = {c for c, v in scores.items() if v >= 0.45}
    assert {"Z1", "Z2", "Z3"} <= passing and scores["Z1"] > scores["Z3"] and "Z4" not in passing
    r = await CareerMatcher(s).find(q)
    assert r.kind == "fuzzy"
    expected = sorted(passing, key=lambda c: (-scores[c], careers[c]))[:MAX_IDS]
    assert list(r.career_ids) == expected
    assert len(set(r.career_ids)) == len(r.career_ids) <= MAX_IDS
    assert r.career_ids[0] == "Z1"
