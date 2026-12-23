"""Report.pathways and Report.interest_scores (YAA-157): approved KB rows only, AC-44."""

from __future__ import annotations

from typing import Any

import pytest

from app.builder import build
from app.report.resolved import interest_scores, plain_text, resolve_pathways
from app.safety.guardrails import EXAM_DATES_LINE, GuardrailRules, exam_line_violations
from tests.builder.conftest import golden


def _divya(snapshot: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    profile = golden("divya")["input"]["profile"]
    return dict(build(profile, snapshot).container), dict(profile)


def test_divya_pathways_titled_steps_and_exam_flag(snapshot: Any, rules: GuardrailRules) -> None:
    container, _ = _divya(snapshot)
    out = resolve_pathways(container, snapshot, rules)
    assert out["main"]["career_id"] == container["main_career_id"]
    assert [a["career_id"] for a in out["alternatives"]] == list(container["alt_career_ids"])
    assert len(out["alternatives"]) == 2
    steps = {str(r["id"]): r for r in snapshot.table("pathway_steps")}
    careers = {str(r["id"]): r for r in snapshot.table("careers")}
    for p, ids in [
        (out["main"], container["steps"]),
        *zip(out["alternatives"], container["alt_steps"], strict=True),
    ]:
        assert p["title"] == careers[p["career_id"]]["title"]
        assert p["area"]
        assert [s["title"] for s in p["steps"]] == [steps[i]["title"] for i in ids]
        for s, i in zip(p["steps"], ids, strict=True):
            assert s["title"]
            assert s["exam_dates"] == bool(steps[i]["exam_ids"])
            assert "<" not in s["text"]
            assert exam_line_violations(s["text"], rules.exam_names) == []
    neet = [s for s in out["main"]["steps"] if "NEET" in s["text"]]
    assert neet and all(s["exam_dates"] for s in neet)
    assert any(EXAM_DATES_LINE in s["text"] for s in neet)


def test_missing_ids_dropped(snapshot: Any, rules: GuardrailRules) -> None:
    container, _ = _divya(snapshot)
    c = {
        **container,
        "steps": [*container["steps"], "NOPE"],
        "alt_career_ids": [*container["alt_career_ids"], "CA_NOPE"],
        "alt_steps": [*container["alt_steps"], ["X"]],
    }
    out = resolve_pathways(c, snapshot, rules)
    assert len(out["main"]["steps"]) == len(container["steps"])
    assert len(out["alternatives"]) == len(container["alt_career_ids"])


def test_interest_scores_sorted_hlt_first(snapshot: Any) -> None:
    _, profile = _divya(snapshot)
    rows = interest_scores(profile)
    assert rows[0]["area"] == "HLT" and rows[0]["name"] == "Heal and care"
    assert [r["score"] for r in rows] == sorted((r["score"] for r in rows), reverse=True)
    assert all(0 <= r["score"] <= 100 for r in rows)


def test_plain_text_strips_html() -> None:
    assert plain_text("a <b>bold</b> &lt;script&gt; move") == "a bold script move"


def test_unknown_main_career_raises(snapshot: Any, rules: GuardrailRules) -> None:
    container, _ = _divya(snapshot)
    with pytest.raises(ValueError):
        resolve_pathways({**container, "main_career_id": "CA_NOPE"}, snapshot, rules)


def test_exam_sites_are_the_approved_https_sources_of_named_exams(
    snapshot: Any, rules: GuardrailRules
) -> None:
    container, _ = _divya(snapshot)
    out = resolve_pathways(container, snapshot, rules)
    exams = {str(r["id"]): r for r in snapshot.table("entrance_exams")}
    named = {
        e
        for sid in [*container["steps"], *(i for s in container["alt_steps"] for i in s)]
        for r in snapshot.table("pathway_steps")
        if str(r["id"]) == sid
        for e in (r.get("exam_ids") or [])
    }
    sites = out["exam_sites"]
    assert sites, "Divya's pathways name at least one exam"
    assert len({s["url"] for s in sites}) == len(sites)
    for s in sites:
        assert s["url"].startswith("https://")
        assert any(
            str(exams[e]["name"]) == s["name"] and exams[e]["source_url"] == s["url"] for e in named
        )
