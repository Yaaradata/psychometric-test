"""The KB the browser tests use (e2e/make_test_kb.py) is enough to build a report for a maths-biology
student, and it is a copy: content/wave1 itself is not changed (YAA-192)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.builder import build
from app.kb.checks import read_dir
from app.kb.load import build_rows
from tests.builder.conftest import ROOT, CsvSnapshot, golden


def test_test_kb_builds_a_report(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("make_test_kb", ROOT / "e2e" / "make_test_kb.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(ROOT / "content" / "wave1", tmp_path)
    problems: list[str] = []
    tables, _ = read_dir(tmp_path, 2_097_152, problems)
    assert not problems, problems
    rows = build_rows(tables, "R1")
    snap = CsvSnapshot(1, {t: tuple({"id": i, **c} for i, c in rs) for t, rs in rows.items()})
    profile = dict(golden("divya")["input"]["profile"])
    profile["education"] = {**profile.get("education", {}), "group": "maths_bio"}
    built = dict(build(profile, snap).container)
    assert built["main_career_id"]
    titles = [c["title"] for c in snap.tables["careers"]]
    assert titles and all(t.endswith("(e2e test)") for t in titles)


def test_wave1_is_still_all_draft() -> None:
    import csv

    for name in ("careers", "courses", "skills", "entrance_exams", "pathway_steps"):
        with (ROOT / "content" / "wave1" / f"{name}.csv").open(encoding="utf-8", newline="") as f:
            assert {r["status"] for r in csv.DictReader(f)} == {"draft"}, name
