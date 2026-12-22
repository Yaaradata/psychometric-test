"""Builder rules: AC-40-44, the 4-step tie rule (each step and their order), blank duration,
"Maths" = "Mathematics", independence from KB row order and career IDs, and purity."""

from __future__ import annotations

import ast
import copy
import json
import random
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from app.builder import BuildError, KbView, RulesConfig, build
from app.builder.kb import years_tenths
from tests.builder.conftest import ENGINE_PERSONAS, GOLDEN, CsvSnapshot, golden

AREAS = ("BLD", "COD", "SCI", "HLT", "PPL", "CRT", "BIZ", "NUM", "GOV", "NAT")


def _profile(name: str, **over: Any) -> dict[str, Any]:
    p: dict[str, Any] = copy.deepcopy(golden(name)["input"]["profile"])
    for k, v in over.items():
        p[k] = v
    return p


# ------------------------------------------------------------------------------------------
# AC-40: determinism
# ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
def test_ac40_100_runs_give_one_output_hash(name: str, snapshot: CsvSnapshot) -> None:
    p = _profile(name)
    results = {(r.output_hash, r.input_hash) for r in (build(p, snapshot) for _ in range(100))}
    assert len(results) == 1


def test_hashes_are_sha256_and_carry_versions(snapshot: CsvSnapshot) -> None:
    r = build(_profile("divya"), snapshot)
    assert len(r.input_hash) == 64 and len(r.output_hash) == 64
    assert r.kb_version == 1 and r.rules_version == "1.0"
    other = build(_profile("divya"), snapshot, RulesConfig(version="1.1"))
    assert other.input_hash != r.input_hash and other.output_hash == r.output_hash


def test_free_text_is_never_read(snapshot: CsvSnapshot) -> None:
    p = _profile("divya")
    q = _profile("divya")
    q["idea"]["text"] = "something completely different"
    assert build(p, snapshot).input_hash == build(q, snapshot).input_hash


def test_build_does_not_change_its_inputs(snapshot: CsvSnapshot) -> None:
    p = _profile("karthik")
    before = copy.deepcopy(p)
    build(p, snapshot)
    assert p == before


def test_builder_imports_no_clock_randomness_io_or_ai() -> None:
    src = Path(__file__).resolve().parents[2] / "app" / "builder"
    banned = {"time", "datetime", "random", "os", "uuid", "secrets", "sqlalchemy", "httpx"}
    for f in ("core.py", "kb.py", "rules.py"):
        tree = ast.parse((src / f).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            for n in names:
                assert n.split(".")[0] not in banned, f"{f} imports {n}"
                assert not n.startswith("app.ai"), f"{f} imports {n}"


# ------------------------------------------------------------------------------------------
# AC-41 / AC-42: idea fit and the confidence-5 rule
# ------------------------------------------------------------------------------------------


def test_ac41_divya_partial_with_long_study_and_hard_subject(snapshot: CsvSnapshot) -> None:
    c = build(_profile("divya"), snapshot).container
    assert c["idea_career_id"] == "CA_DOCTOR"
    assert c["idea_fit"] == "partial"
    assert c["concerns"] == ["long_study", "hard_subject_in_exam"]


def test_ac41_group_not_eligible_for_the_idea_is_low(snapshot: CsvSnapshot) -> None:
    p = _profile("divya")
    p["education"]["group"] = "commerce"
    c = build(p, snapshot).container
    assert c["idea_fit"] == "low"


def test_ac42_low_fit_and_confidence_5_keeps_the_idea(snapshot: CsvSnapshot) -> None:
    p = _profile("sneha")
    assert p["idea"]["confidence"] == 5
    c = build(p, snapshot).container
    assert c["idea_fit"] == "low"
    assert c["main_career_id"] == c["idea_career_id"] == "CA_SOFTWARE_DEV"
    assert c["main_rule"] == "idea_low_but_very_sure"
    assert len(c["alt_career_ids"]) == 2
    assert "drop" not in str(c).lower()


def test_ac42_low_fit_and_confidence_3_takes_the_best_fit(snapshot: CsvSnapshot) -> None:
    p = _profile("sneha")
    p["idea"]["confidence"] = 3
    c = build(p, snapshot).container
    assert c["idea_fit"] == "low" and c["idea_career_id"] == "CA_SOFTWARE_DEV"
    assert c["main_career_id"] == c["rank"][0]["career_id"] != "CA_SOFTWARE_DEV"
    assert c["main_rule"] == "idea_low_top_ranked"


def test_unmatched_idea_takes_the_top_ranked_career(snapshot: CsvSnapshot) -> None:
    p = _profile("divya")
    p["idea"]["matched_career_ids"] = []
    c = build(p, snapshot).container
    assert c["main_career_id"] == c["rank"][0]["career_id"]
    assert c["main_rule"] == "idea_not_in_list" and c["idea_fit"] is None


# ------------------------------------------------------------------------------------------
# AC-43 / AC-44
# ------------------------------------------------------------------------------------------


def _variants() -> list[dict[str, Any]]:
    out = []
    for n in ENGINE_PERSONAS:
        out.append(_profile(n))
        out.append(_profile(n, interests_wide=True))
        out.append(_profile(n, idea=None))
    return out


@pytest.mark.parametrize("p", _variants())
def test_ac43_two_alternatives_one_from_another_area(p: dict[str, Any], kb: KbView) -> None:
    c = build(p, kb).container
    alts = c["alt_career_ids"]
    main_area = kb.careers[c["main_career_id"]].main_area
    assert len(alts) == 2 and len(set(alts)) == 2 and c["main_career_id"] not in alts
    assert any(kb.careers[a].main_area != main_area for a in alts)
    if p["interests_wide"]:
        areas = {kb.careers[a].main_area for a in alts}
        assert len(areas) == 2 and main_area not in areas


@pytest.mark.parametrize("p", _variants())
def test_ac44_every_id_is_a_kb_row(p: dict[str, Any], snapshot: CsvSnapshot) -> None:
    c = build(p, snapshot).container
    ids = {t: {r["id"] for r in snapshot.table(t)} for t in snapshot.tables}
    careers = [c["main_career_id"], *c["alt_career_ids"], *[r["career_id"] for r in c["rank"]]]
    assert set(careers) <= ids["careers"]
    assert set(c["steps"]) | {s for a in c["alt_steps"] for s in a} <= ids["pathway_steps"]
    assert set(c["courses"]) <= ids["courses"]
    assert set(c["skills"]) <= ids["skills"]
    assert set(c["exams"]) <= ids["entrance_exams"]
    assert set(c["next_actions"]) <= ids["action_templates"] | ids["pathway_steps"]
    assert set(c["talk_it_over"]) <= ids["talk_it_over_questions"]
    assert len(c["next_actions"]) == 3


def test_release_2_stage_is_refused(snapshot: CsvSnapshot) -> None:
    with pytest.raises(BuildError):
        build(_profile("divya", stage="final_year"), snapshot)


# ------------------------------------------------------------------------------------------
# Tie rule: a small made-up KB where rank scores tie on purpose
# ------------------------------------------------------------------------------------------


class MiniKb:
    version = 7

    def __init__(self, careers: list[dict[str, Any]], exams: list[dict[str, Any]] | None = None):
        self.tables: dict[str, list[dict[str, Any]]] = {
            "careers": careers,
            "entrance_exams": exams or [],
        }

    def table(self, name: str) -> list[dict[str, Any]]:
        return self.tables.get(name, [])


def career(cid: str, tp: int, main: str = "COD", second: str = "SCI", **kw: Any) -> dict[str, Any]:
    return {
        "id": cid,
        "main_area": main,
        "second_area": second,
        "eligible_12th_groups": ["all"],
        "years_until_earning": kw.get("years", "3 years"),
        "exam_ids": kw.get("exams", []),
        "subjects_used": kw.get("subjects", []),
        "tie_priority": tp,
    }


def mini_profile(**kw: Any) -> dict[str, Any]:
    scores = dict.fromkeys(AREAS, 0) | {"COD": 75, "SCI": 50} | kw.pop("scores", {})
    p: dict[str, Any] = {
        "stage": "studying_12th",
        "education": {"group": "maths_cs", "marks_band": "75_90"},
        "subjects": {"liked": kw.pop("liked", []), "hard": kw.pop("hard", [])},
        "idea": kw.pop("idea", None),
        "worries": [],
        "constraints": {
            "study_years": kw.pop("study_years", "6_plus"),
            "earn_soon": kw.pop("earn_soon", "few_years_ok"),
        },
        "interest_scores": scores,
        "interests_wide": False,
        "worth_exploring": [],
        "strengths": {},
    }
    return p


def order(kb: MiniKb, p: dict[str, Any]) -> list[str]:
    return [r["career_id"] for r in build(p, kb).container["rank"]]


FILLER = [
    career("CA_F1", 90, main="NAT", second="BLD"),
    career("CA_F2", 91, main="NAT", second="BLD"),
]


def test_step4_lower_tie_priority_never_the_career_id() -> None:
    kb = MiniKb([career("CA_A", 2), career("CA_Z", 1), *FILLER])
    assert order(kb, mini_profile())[:2] == ["CA_Z", "CA_A"]
    notes = build(mini_profile(), kb).container["tie_notes"]["main"]
    assert notes == [{"step": 4, "first": "CA_Z", "second": "CA_A"}]


def test_step3_more_liked_subjects_first() -> None:
    kb = MiniKb([career("CA_A", 1), career("CA_B", 2, subjects=["Physics"]), *FILLER])
    assert order(kb, mini_profile(liked=["Physics"]))[:2] == ["CA_B", "CA_A"]


def test_step3_then_fewer_hard_subjects_tested() -> None:
    exams = [{"id": "EX_X", "subjects_tested": "Physics, Chemistry", "high_competition": None}]
    kb = MiniKb([career("CA_A", 1, exams=["EX_X"]), career("CA_B", 2), *FILLER], exams)
    assert order(kb, mini_profile(hard=["Chemistry"]))[:2] == ["CA_B", "CA_A"]


def test_maths_matches_mathematics() -> None:
    kb = MiniKb([career("CA_A", 1), career("CA_B", 2, subjects=["Mathematics"]), *FILLER])
    assert order(kb, mini_profile(liked=["Maths"]))[:2] == ["CA_B", "CA_A"]
    exams = [{"id": "EX_M", "subjects_tested": "Maths, Physics", "high_competition": None}]
    kb2 = MiniKb([career("CA_A", 1, exams=["EX_M"]), career("CA_B", 2), *FILLER], exams)
    assert order(kb2, mini_profile(hard=["Mathematics"]))[:2] == ["CA_B", "CA_A"]


def test_step2_fewer_conflicts_first() -> None:
    # CA_A: 2x75 + 50 - 20 (6 years > 5: long study) = 180; CA_B: 2x65 + 50 = 180, no conflict.
    kb = MiniKb(
        [
            career("CA_A", 1, years="6 years"),
            career("CA_B", 2, main="BIZ", years="3 years"),
            *FILLER,
        ]
    )
    p = mini_profile(study_years="4_5", scores={"BIZ": 65})
    c = build(p, kb).container
    assert [r["career_id"] for r in c["rank"]][:2] == ["CA_B", "CA_A"]
    assert c["rank"][0]["rank_score_half_points"] == c["rank"][1]["rank_score_half_points"]
    assert c["tie_notes"]["main"][0]["step"] == 2


def test_step2_earn_soon_shorter_route_first() -> None:
    kb = MiniKb([career("CA_A", 1, years="4 years"), career("CA_B", 2, years="2 years"), *FILLER])
    assert order(kb, mini_profile(earn_soon="quickly"))[:2] == ["CA_B", "CA_A"]
    assert order(kb, mini_profile())[:2] == ["CA_A", "CA_B"]  # not in a hurry: no duration step


def test_blank_duration_counts_as_longest() -> None:
    for blank in ("", "Varies by route"):
        kb = MiniKb([career("CA_A", 1, years=blank), career("CA_B", 2, years="4 years"), *FILLER])
        assert order(kb, mini_profile(earn_soon="quickly"))[:2] == ["CA_B", "CA_A"]


def test_step1_alternatives_avoid_the_main_entrance_exam() -> None:
    exams = [{"id": "EX_X", "subjects_tested": "", "high_competition": None}]
    kb = MiniKb(
        [
            career("CA_MAIN", 5, main="HLT", exams=["EX_X"]),
            career("CA_A", 1, exams=["EX_X"]),
            career("CA_B", 2),
            career("CA_F1", 90, main="NAT", second="BLD"),
        ],
        exams,
    )
    idea = {"matched_career_ids": ["CA_MAIN"], "source": None, "confidence": 5}
    p = mini_profile(idea=idea, scores={"HLT": 100})
    c = build(p, kb).container
    assert c["main_career_id"] == "CA_MAIN"
    assert c["alt_career_ids"][0] == "CA_B"  # same score as CA_A, no shared exam
    assert c["tie_notes"]["alternatives"][0] == {"step": 1, "first": "CA_B", "second": "CA_A"}
    assert order(kb, p).index("CA_A") < order(kb, p).index("CA_B")  # ranking: no step 1


def test_step_order_1_before_2_before_3_before_4() -> None:
    exams = [{"id": "EX_X", "subjects_tested": "Physics", "high_competition": None}]
    # step 2 beats step 3: CA_B has a liked subject but a conflict (scores equalised).
    kb = MiniKb(
        [
            career("CA_A", 9, main="BIZ", years="3 years"),
            career("CA_B", 1, years="6 years", subjects=["Physics"]),
            *FILLER,
        ]
    )
    p = mini_profile(study_years="4_5", liked=["Physics"], scores={"BIZ": 65})
    assert order(kb, p)[:2] == ["CA_A", "CA_B"]
    # step 3 beats step 4: CA_A has the worse tie_priority but uses the liked subject.
    kb = MiniKb([career("CA_A", 9, subjects=["Physics"]), career("CA_B", 1), *FILLER])
    assert order(kb, mini_profile(liked=["Physics"]))[:2] == ["CA_A", "CA_B"]
    # step 1 beats step 2: the alternative without the main exam wins despite a conflict.
    kb = MiniKb(
        [
            career("CA_MAIN", 5, main="HLT", exams=["EX_X"]),
            career("CA_A", 1, main="BIZ", exams=["EX_X"], years="3 years"),
            career("CA_B", 2, years="6 years"),
            career("CA_F1", 90, main="NAT", second="BLD"),
        ],
        exams,
    )
    idea = {"matched_career_ids": ["CA_MAIN"], "source": None, "confidence": 5}
    p = mini_profile(idea=idea, study_years="4_5", scores={"HLT": 100, "BIZ": 65})
    c = build(p, kb).container
    assert c["alt_career_ids"][0] == "CA_B"
    assert c["tie_notes"]["alternatives"][0]["step"] == 1


# ------------------------------------------------------------------------------------------
# Independence from row order and from career IDs
# ------------------------------------------------------------------------------------------


def _rename(value: Any, m: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return m.get(value, value)
    if isinstance(value, Mapping):
        return {_rename(k, m): _rename(v, m) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_rename(v, m) for v in value]
    return value


CAREER_REF_COLS = {
    "careers": ("id",),
    "pathway_steps": ("career_id",),
    "deep_dive_sets": ("career_id",),
    "action_templates": ("trigger_code",),
    "career_aliases": ("maps_to_career_ids",),
}


@pytest.mark.parametrize("name", ENGINE_PERSONAS)
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_shuffled_rows_and_renamed_career_ids_change_nothing(
    name: str, seed: int, snapshot: CsvSnapshot
) -> None:
    rnd = random.Random(seed)
    ids = sorted(r["id"] for r in snapshot.table("careers"))
    new = [f"ZZ_{i:03d}" for i in range(len(ids))]
    rnd.shuffle(new)
    fwd = dict(zip(ids, new, strict=True))
    back = {v: k for k, v in fwd.items()}
    tables: dict[str, tuple[Mapping[str, Any], ...]] = {}
    for t, rows in snapshot.tables.items():
        cols = CAREER_REF_COLS.get(t, ())
        out = [{k: (_rename(v, fwd) if k in cols else v) for k, v in r.items()} for r in rows]
        rnd.shuffle(out)
        tables[t] = tuple(out)
    shuffled = CsvSnapshot(snapshot.version, tables)
    p = _profile(name)
    if p.get("idea"):
        p["idea"]["matched_career_ids"] = _rename(p["idea"]["matched_career_ids"], fwd)
    if p.get("reality_check"):
        p["reality_check"]["career_id"] = fwd[p["reality_check"]["career_id"]]
    base = build(_profile(name), snapshot).container
    got = build(p, shuffled).container
    assert _rename(got, back) == base


# ------------------------------------------------------------------------------------------
# Years parsing (same reading as prototype/tools/build_data.py)
# ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "tenths"),
    [
        ("5.5 years", 55),
        ("3 years", 30),
        ("2 to 3 years", 30),
        ("3 or 4 years", 30),
        ("1 year plus 2 years of training", 10),
        ("4 years or more", 40),
        ("Varies by route", None),
        ("", None),
        (None, None),
    ],
)
def test_years_tenths(text: str | None, tenths: int | None) -> None:
    assert years_tenths(text) == tenths


def test_years_match_the_prototype_reading_for_every_career(kb: KbView) -> None:
    proto = json.loads((GOLDEN / "_kb_years.json").read_text(encoding="utf-8"))
    assert set(proto) == set(kb.careers)
    for cid, y in proto.items():
        assert kb.careers[cid].years == (None if y is None else round(y * 10)), cid
