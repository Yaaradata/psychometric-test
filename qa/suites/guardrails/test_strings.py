"""G-05: no student-facing string says "teacher can look" (P2 wording)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
PHRASE = "teacher can look"


def _flatten(node: object) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for v in node.values() for s in _flatten(v)]
    if isinstance(node, list):
        return [s for v in node for s in _flatten(v)]
    return []


def _kb_strings() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for path in sorted((ROOT / "content" / "wave1").glob("*.csv")):
        with open(path, encoding="utf-8", newline="") as fh:
            for i, row in enumerate(csv.DictReader(fh), start=2):
                out += [(f"{path.name}:{i}", v) for v in row.values() if v]
    return out


@pytest.mark.gate("G-05")
def test_app_string_file_never_says_teacher_can_look() -> None:
    strings = _flatten(json.loads((ROOT / "app" / "strings" / "en.json").read_text("utf-8")))
    assert strings, "app/strings/en.json has no strings: the check would pass for the wrong reason"
    assert [s for s in strings if PHRASE in s.lower()] == []


@pytest.mark.gate("G-05")
def test_kb_text_never_says_teacher_can_look() -> None:
    rows = _kb_strings()
    assert len(rows) > 1000
    assert [where for where, v in rows if PHRASE in " ".join(v.lower().split())] == []


@pytest.mark.gate("G-05")
def test_api_source_never_says_teacher_can_look() -> None:
    files = sorted((ROOT / "api" / "app").rglob("*.py"))
    assert files
    assert [str(f) for f in files if PHRASE in f.read_text("utf-8").lower()] == []
