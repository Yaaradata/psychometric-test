"""Fixtures: the wave-1 KB, the approved `report_template` sheet, and the 5 persona documents."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import pytest

from app.builder import build
from app.report.doc import build_report_doc
from app.report.template import Templates
from app.safety.guardrails import GuardrailRules
from tests.builder.conftest import ENGINE_PERSONAS, CsvSnapshot, golden, load_snapshot

ROOT = Path(__file__).resolve().parents[3]
WAVE1 = ROOT / "content" / "wave1"
TEMPLATE_SHEET = ROOT / "docs" / "brief" / "kb-release1" / "report_template.csv"


def _csv(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="session")
def snapshot() -> CsvSnapshot:
    return load_snapshot()


@pytest.fixture(scope="session")
def templates() -> Templates:
    return Templates.from_rows(_csv(TEMPLATE_SHEET))


@pytest.fixture(scope="session")
def rules(snapshot: CsvSnapshot) -> GuardrailRules:
    banned = tuple(r["phrase"] for r in _csv(WAVE1 / "banned_phrases.csv"))
    names: list[str] = []
    index: dict[str, str] = {}
    for r in snapshot.table("entrance_exams"):
        n = str(r["name"]).strip()
        if r.get("kind") == "exam":
            first = n.split()[0]
            for x in (
                n,
                n.split(" (")[0].strip(),
                first if first.isupper() and len(first) >= 3 else "",
            ):
                if x and x not in names:
                    names.append(x)
        index[n] = r["id"]
    for r in snapshot.table("careers"):
        index[str(r["title"])] = r["id"]
    for r in snapshot.table("courses"):
        index[str(r["name"])] = r["id"]
    used_for = tuple(
        str(r["used_for"]) for r in snapshot.table("entrance_exams") if r.get("used_for")
    )
    return GuardrailRules(
        banned_phrases=banned, exam_names=tuple(names), title_index=index, kb_phrases=used_for
    )


def persona_doc(name: str, snapshot: CsvSnapshot, **kw: Any) -> dict[str, Any]:
    g = golden(name)
    profile = g["input"]["profile"]
    container = build(profile, snapshot).container
    return build_report_doc(container, profile, snapshot, **kw)


@pytest.fixture(scope="session")
def docs(snapshot: CsvSnapshot) -> dict[str, dict[str, Any]]:
    return {n: persona_doc(n, snapshot) for n in ENGINE_PERSONAS}
