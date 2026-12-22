"""The builder equals the prototype engine on every persona, field by field (YAA-64).

Golden files: `node prototype/tests/export_golden.js` (KB regenerated from content/wave1 on main).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.builder import BuildError, KbView, build
from tests.builder.conftest import ENGINE_PERSONAS, R2_SAMPLES, CsvSnapshot, golden

# Fingerprints of the prototype report with the KB on main (after 4dc55d0). divya changed from
# cd49c1bb to 575286cc when the prototype KB was regenerated (YAA-125): the report wording moved,
# her pathway did not. Pinned so a stale golden file is noticed.
FINGERPRINTS = {
    "divya": "575286cc",
    "arjun": "89094a55",
    "meena": "34efa507",
    "karthik": "d901850d",
    "sneha": "6b8bbf2b",
}

SAME_NAME = (
    "main_career_id",
    "alt_career_ids",
    "idea_career_id",
    "idea_fit",
    "concerns",
    "high_competition",
    "steps",
    "alt_steps",
    "courses",
    "exams",
    "skills",
    "next_actions",
    "worry_lines",
    "talk_it_over",
    "worth_exploring",
    "interests_wide",
)


def _built(name: str, snapshot: CsvSnapshot) -> tuple[dict[str, Any], dict[str, Any]]:
    g = golden(name)
    return dict(build(g["input"]["profile"], snapshot).container), g["output"]


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
@pytest.mark.parametrize("field", SAME_NAME)
def test_field_equals_golden(name: str, field: str, snapshot: CsvSnapshot) -> None:
    got, exp = _built(name, snapshot)
    assert got[field] == exp[field]


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_top8_rank_order_and_scores_equal_golden(name: str, snapshot: CsvSnapshot) -> None:
    got, exp = _built(name, snapshot)
    assert [
        (r["career_id"], r["rank_score_half_points"], r["conflicts"], r["strength_adj"])
        for r in got["rank"]
    ] == [
        (r["career_id"], r["rank_score_half_points"], r["conflicts"], r["strength_adj"])
        for r in exp["rank_top8"]
    ]
    assert all(r["rank_score_half_points"] == 2 * r["rank_score"] for r in exp["rank_top8"])


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_tie_notes_equal_golden(name: str, snapshot: CsvSnapshot) -> None:
    got, exp = _built(name, snapshot)
    for part in ("main", "alternatives"):
        assert [n["step"] for n in got["tie_notes"][part]] == exp["tie_notes"][part]


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_golden_fingerprint_recorded(name: str) -> None:
    assert golden(name)["prototype_fingerprint"] == FINGERPRINTS[name]


def test_karthik_alternatives_follow_the_corrected_kb(snapshot: CsvSnapshot) -> None:
    got, _ = _built("karthik", snapshot)
    assert got["main_career_id"] == "CA_DIPLOMA_CIVIL"
    assert got["alt_career_ids"] == ["CA_WELDER", "CA_HORTICULTURIST"]


@pytest.mark.parametrize("name", R2_SAMPLES)
def test_r2_samples_ids_exist_and_alternatives_differ_in_area(name: str, kb: KbView) -> None:
    """The R2 samples are fixed, hand-made reports in the prototype (not engine output), and the
    R1 KB has no degree links, so the builder cannot derive them. What is checked: their IDs are
    KB careers, the recorded areas are right, and an alternative differs from the main area."""
    out = golden(name)["output"]
    ids = [out["main_career_id"], *out["alt_career_ids"]]
    assert all(i in kb.careers for i in ids)
    assert out["areas"] == [kb.careers[i].main_area for i in ids]
    assert any(a != out["areas"][0] for a in out["areas"][1:])
    assert len(out["alt_career_ids"]) == 2


@pytest.mark.parametrize("name", R2_SAMPLES)
def test_r2_stage_is_refused_clearly_in_release_1(name: str, snapshot: CsvSnapshot) -> None:
    g = golden(name)
    profile = {"stage": g["input"]["stage"], "interest_scores": g["input"]["interest_scores"]}
    with pytest.raises(BuildError, match="not built in Release 1"):
        build(profile, snapshot)
