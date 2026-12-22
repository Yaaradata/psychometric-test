"""Release 2 builder paths (YAA-84): the semester plan, degree eligibility, the rare-degree
fallback and the stage 4 masters plan. AC-84, AC-85, AC-86 and the R2 sample personas, tested
against the fixture KB in tests/fixtures/kb_r2 (wave-2 content is not approved yet)."""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app.builder import BuildError, KbView, build
from app.builder.stages_r2 import AREA_ORDER, interest_ranking, semester_plan
from tests.builder.conftest import R2_SAMPLES, CsvSnapshot, golden

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "kb_r2" / "kb.json"
S45 = ("EX_CAT", "EX_GATE", "EX_TANCET", "EX_TNPSC", "EX_UPSC", "EX_IBPS", "other", "none")


@dataclass(frozen=True)
class FixtureSnapshot:
    version: int
    tables: Mapping[str, tuple[Mapping[str, Any], ...]]

    def table(self, name: str) -> Iterable[Mapping[str, Any]]:
        return self.tables.get(name, ())


def _load() -> FixtureSnapshot:
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return FixtureSnapshot(raw["version"], {k: tuple(v) for k, v in raw["tables"].items()})


@pytest.fixture(scope="module")
def kb2() -> KbView:
    return KbView.of(_load())


def _profile(name: str, **edu: Any) -> dict[str, Any]:
    """Profile of an R2 sample persona: its golden inputs plus the stage 3-4 slots."""
    g = golden(name)["input"]
    never = g["never_tried"]
    worth = sorted(never, key=lambda a: (-never[a], AREA_ORDER.index(a)))[:2]
    return {
        "stage": g["stage"],
        "interest_scores": g["interest_scores"],
        "worth_exploring": worth,
        "education": edu,
    }


def priya(year: int = 2, degree: str | None = "DG_BSC_CS") -> dict[str, Any]:
    return _profile("priya", degree=degree, year=year, score_band="60_75")


def karthi(plan: str = "job", planned: tuple[str, ...] = ()) -> dict[str, Any]:
    p = _profile("karthi", degree="DG_BCOM", year="final")
    p["plan_after_degree"] = plan
    p["exams"] = {"planned": list(planned)}
    return p


def _plan_map(container: Mapping[str, Any]) -> dict[int, list[tuple[str, str]]]:
    return {
        e["semester"]: [(i["kind"], i["id"]) for i in e["items"]]
        for e in container["semester_plan"]
    }


# ------------------------------------------------------------------------------------------
# AC-84: stage 3, year 2 -> semester plan 3 to 6, no dates
# ------------------------------------------------------------------------------------------


def test_ac84_year2_plan_runs_semester_3_to_6(kb2: KbView) -> None:
    c = build(priya(2), kb2, release="R2").container
    assert [e["semester"] for e in c["semester_plan"]] == [3, 4, 5, 6]


def test_ac84_plan_has_no_dates(kb2: KbView) -> None:
    c = build(priya(2), kb2, release="R2").container
    text = json.dumps(c["semester_plan"])
    months = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
    assert not re.search(rf"\b(19|20)\d\d\b|{months}", text, re.I)
    assert all(set(e) == {"semester", "items"} for e in c["semester_plan"])


def test_plan_places_steps_by_their_when_tag(kb2: KbView) -> None:
    m = _plan_map(build(priya(2), kb2, release="R2").container)
    main = "CA_DATA_ANALYST"
    assert (("step", f"{main}_S2")) in m[3]  # sem_any: the first semester to come
    assert (("step", f"{main}_S3")) in m[4]  # sem_mid
    assert (("step", f"{main}_S4")) in m[4]  # summer: after semester 4 (6 is the last)
    assert [("step", f"{main}_S5")] == [x for x in m[5] if x[0] == "step"]  # final_sem: 5 then 6
    assert [("step", f"{main}_S6")] == [x for x in m[6] if x[0] == "step"]
    placed = [x for items in m.values() for x in items if x[0] == "step"]
    assert not any(i.endswith(("_S1", "_S7", "_S8")) for _, i in placed)  # course, job, growth


def test_internships_go_in_summers(kb2: KbView) -> None:
    c = build(priya(2), kb2, release="R2").container
    assert c["internships"] == ["IT_DATA_PROJECT", "IT_LAB"]
    m = _plan_map(c)
    assert [x for x in m[4] if x[0] == "internship"] == [
        ("internship", "IT_DATA_PROJECT"),
        ("internship", "IT_LAB"),
    ]
    assert not any(x[0] == "internship" for s in (3, 5, 6) for x in m[s])


@pytest.mark.parametrize(
    ("year", "degree", "sems"),
    [
        (1, "DG_BSC_CS", [1, 2, 3, 4, 5, 6]),
        (3, "DG_BSC_CS", [5, 6]),
        (2, "DG_BTECH", [3, 4, 5, 6, 7, 8]),
    ],
)
def test_plan_runs_from_the_current_semester_to_the_last(
    year: int, degree: str, sems: list[int], kb2: KbView
) -> None:
    c = build(priya(year, degree), kb2, release="R2").container
    assert [e["semester"] for e in c["semester_plan"]] == sems


def test_year1_has_two_summers_for_two_internships(kb2: KbView) -> None:
    c = build(priya(1), kb2, release="R2").container
    m = _plan_map(c)
    assert [x[1] for x in m[2] if x[0] == "internship"] == ["IT_DATA_PROJECT"]
    assert [x[1] for x in m[4] if x[0] == "internship"] == ["IT_LAB"]


def test_last_year_has_no_summer_so_summer_items_use_the_first_semester(kb2: KbView) -> None:
    m = _plan_map(build(priya(3), kb2, release="R2").container)
    assert ("step", "CA_DATA_ANALYST_S4") in m[5]
    assert ("internship", "IT_DATA_PROJECT") in m[5]


def test_semester_plan_is_only_for_stage_3(kb2: KbView) -> None:
    c = build(karthi(), kb2, release="R2").container
    assert "semester_plan" not in c


def test_single_final_semester_step_goes_in_the_last_semester(kb2: KbView) -> None:
    steps = [s for s in kb2.steps["CA_DATA_ANALYST"] if s.id.endswith("_S6")]
    plan = semester_plan(steps, [], 2, 6)
    assert {e["semester"]: [i["id"] for i in e["items"]] for e in plan}[6] == ["CA_DATA_ANALYST_S6"]


# ------------------------------------------------------------------------------------------
# AC-85: a degree with no KB pathway
# ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("degree", ["DG_RARE", "other", None, "DG_NOT_IN_KB"])
def test_ac85_degree_without_pathway_uses_top_2_areas_and_logs(
    degree: str | None, kb2: KbView
) -> None:
    c = build(priya(2, degree), kb2, release="R2").container
    assert c["missing_degree_log"] == {"stage": "college_1_3"}
    assert c["top_areas"] == ["COD", "SCI"]
    ids = [c["main_career_id"], *c["alt_career_ids"]]
    assert all(kb2.careers[i].main_area in ("COD", "SCI") for i in ids)
    assert all(kb2.careers[i].any_degree for i in ids)
    assert len(c["alt_career_ids"]) == 2


def test_ac85_known_degree_writes_no_log(kb2: KbView) -> None:
    assert build(priya(2), kb2, release="R2").container["missing_degree_log"] is None


def test_degree_eligibility_limits_the_careers(kb2: KbView) -> None:
    c = build(priya(2), kb2, release="R2").container
    ids = {r["career_id"] for r in c["rank"]}
    assert ids == {
        "CA_DATA_ANALYST",
        "CA_SOFTWARE_DEV",
        "CA_STATISTICIAN",
        "CA_WEB_DESIGNER",
        "CA_LAB_TECH",
    }
    b = build(karthi(), kb2, release="R2").container
    assert {r["career_id"] for r in b["rank"]}.isdisjoint(ids)


def test_degree_with_fewer_than_3_careers_is_topped_up_without_a_log(kb2: KbView) -> None:
    c = build(priya(2, "DG_BTECH"), kb2, release="R2").container  # linked to 1 career
    assert c["missing_degree_log"] is None
    assert len({r["career_id"] for r in c["rank"]}) >= 3


def test_too_few_careers_is_a_clear_error() -> None:
    snap = _load()
    tables = {k: v for k, v in snap.tables.items()}
    tables["careers"] = tuple(
        {**c, "degree_ids": [], "open_to_any_degree": False} for c in snap.tables["careers"]
    )
    with pytest.raises(BuildError, match="open to this degree"):
        build(priya(2), FixtureSnapshot(1, tables), release="R2")


# ------------------------------------------------------------------------------------------
# AC-86: stage 4, plan = masters
# ------------------------------------------------------------------------------------------


def test_ac86_stage4_steps_start_from_final_year(kb2: KbView) -> None:
    c = build(karthi("masters", ("EX_CAT",)), kb2, release="R2").container
    assert c["steps"] == ["CA_ACCOUNTS_EXEC_S6", "CA_ACCOUNTS_EXEC_S7", "CA_ACCOUNTS_EXEC_S8"]
    assert all(s.endswith(("_S6", "_S7", "_S8")) for alt in c["alt_steps"] for s in alt)


def test_ac86_masters_exams_come_from_the_s45_list(kb2: KbView) -> None:
    planned = ("EX_GATE", "EX_CAT", "other", "none", "EX_NOT_IN_KB")
    c = build(karthi("masters", planned), kb2, release="R2").container
    assert c["exams"] == ["EX_CAT", "EX_GATE"]
    assert set(c["exams"]) <= set(S45)


def test_other_plans_take_exams_from_the_career_steps(kb2: KbView) -> None:
    c = build(karthi("job", ("EX_CAT",)), kb2, release="R2").container
    assert c["exams"] == ["EX_IBPS"]


def test_stage4_is_not_asked_for_marks(kb2: KbView) -> None:
    c = build(karthi(), kb2, release="R2").container
    assert "marks_unknown" not in c["notes"] and "study_years_unknown" not in c["notes"]


# ------------------------------------------------------------------------------------------
# The two R2 sample personas equal their golden files (BE8)
# ------------------------------------------------------------------------------------------


def _sample(name: str) -> dict[str, Any]:
    return priya() if name == "priya" else karthi()


@pytest.mark.parametrize("name", R2_SAMPLES)
def test_r2_sample_equals_golden(name: str, kb2: KbView) -> None:
    exp = golden(name)["output"]
    c = build(_sample(name), kb2, release="R2").container
    assert c["main_career_id"] == exp["main_career_id"]
    assert c["alt_career_ids"] == exp["alt_career_ids"]
    assert c["interest_ranking"] == exp["interest_ranking"]
    assert c["top_areas"] == exp["top_areas"]
    assert c["worth_exploring"] == exp["worth_exploring"]
    ids = [c["main_career_id"], *c["alt_career_ids"]]
    assert [kb2.careers[i].main_area for i in ids] == exp["areas"]


def test_interest_ranking_breaks_equal_scores_by_the_fixed_area_order() -> None:
    assert interest_ranking({}) == list(AREA_ORDER)
    assert interest_ranking({"NAT": 50, "BLD": 50})[:2] == ["BLD", "NAT"]


# ------------------------------------------------------------------------------------------
# R1 is unchanged, and the builder stays deterministic
# ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", R2_SAMPLES)
def test_release_1_still_refuses_stages_3_and_4(name: str, kb2: KbView) -> None:
    with pytest.raises(BuildError, match="not built in Release 1"):
        build(_sample(name), kb2)


@pytest.mark.parametrize("name", ["divya", "arjun", "meena", "karthik", "sneha"])
def test_r1_personas_build_the_same_under_r2(name: str, snapshot: CsvSnapshot) -> None:
    p = golden(name)["input"]["profile"]
    a, b = build(p, snapshot), build(p, snapshot, release="R2")
    assert a.output_hash == b.output_hash and a.input_hash == b.input_hash
    assert not {"semester_plan", "missing_degree_log", "top_areas"} & set(b.container)


@pytest.mark.parametrize("make", [priya, karthi, lambda: priya(2, "DG_RARE")])
def test_100_runs_give_one_output_hash(make: Any, kb2: KbView) -> None:
    p = make()
    runs = (build(p, kb2, release="R2") for _ in range(100))
    assert len({(r.output_hash, r.input_hash) for r in runs}) == 1


def test_r2_build_does_not_change_its_input_or_depend_on_row_order() -> None:
    p = priya()
    before = copy.deepcopy(p)
    snap = _load()
    one = build(p, snap, release="R2")
    rev = FixtureSnapshot(snap.version, {k: tuple(reversed(v)) for k, v in snap.tables.items()})
    assert p == before
    assert build(p, rev, release="R2").output_hash == one.output_hash
