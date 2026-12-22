"""A KB snapshot stand-in built from the sheets on main (content/wave1), the same KB the golden
files were exported from. The KB read service (BE4) hands the builder approved rows in the same
shape: `version`, `table(name)` -> rows with `id` plus the KB columns."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from app.builder import KbView
from app.kb.checks import read_dir
from app.kb.load import build_rows

ROOT = Path(__file__).resolve().parents[3]
GOLDEN = Path(__file__).resolve().parents[1] / "golden"
ENGINE_PERSONAS = ("divya", "arjun", "meena", "karthik", "sneha")
R2_SAMPLES = ("priya", "karthi")


@dataclass(frozen=True)
class CsvSnapshot:
    version: int
    tables: Mapping[str, tuple[Mapping[str, Any], ...]]

    def table(self, name: str) -> Iterable[Mapping[str, Any]]:
        return self.tables.get(name, ())


def load_snapshot(version: int = 1) -> CsvSnapshot:
    problems: list[str] = []
    tables, _ = read_dir(ROOT / "content" / "wave1", 2_097_152, problems)
    assert not problems, problems
    rows = build_rows(tables, "R1")
    return CsvSnapshot(version, {t: tuple({"id": i, **c} for i, c in rs) for t, rs in rows.items()})


def golden(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((GOLDEN / f"{name}.json").read_text(encoding="utf-8"))
    return data


@pytest.fixture(scope="session")
def snapshot() -> CsvSnapshot:
    return load_snapshot()


@pytest.fixture(scope="session")
def kb(snapshot: CsvSnapshot) -> KbView:
    return KbView.of(snapshot)
