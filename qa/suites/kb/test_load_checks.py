"""G-03: KB load checks, black-box through the loader's command line (`python -m app.kb.load`).

The module's own tests (api/tests/test_kb_load.py) call `load()`. This gate runs the same checks the
way an operator does: exit code, stderr text, "Nothing was written", on copies of content/wave1.
No database: every run uses --dry-run. Rows that need migration 0010 columns (#28) are not here yet.
"""

from __future__ import annotations

import csv
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

import harness  # noqa: F401  (puts api/ on sys.path)
from app.kb.load import main

WAVE1 = Path(__file__).resolve().parents[3] / "content" / "wave1"
Rows = list[dict[str, str]]


def tamper(tmp: Path, name: str, fn: Callable[[Rows], None]) -> Path:
    folder = tmp / "wave1"
    shutil.copytree(WAVE1, folder)
    path = folder / name
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields, rows = list(reader.fieldnames or []), list(reader)
    fn(rows)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return folder


def career(rows: Rows, cid: str) -> dict[str, str]:
    return next(r for r in rows if r["career_id"] == cid)


def run(folder: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = main([str(folder), "--release", "R1", "--dry-run"])
    return code, capsys.readouterr().err


@pytest.mark.gate("G-03")
def test_content_on_main_passes_the_load_checks(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(WAVE1), "--release", "R1", "--dry-run"]) == 0
    assert "0 problems" in capsys.readouterr().out


@pytest.mark.gate("G-03")
def test_blank_second_area_gives_the_exact_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tamper(tmp_path, "careers.csv", lambda rs: career(rs, "CA_DOCTOR").update(second_area=""))
    code, err = run(folder, capsys)
    assert code == 1
    assert "Nothing was written." in err
    assert "careers.csv: second_area is blank for CA_DOCTOR. Every career needs a second area." in err


@pytest.mark.gate("G-03")
def test_second_area_equal_to_main_area_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def same(rs: Rows) -> None:
        r = career(rs, "CA_DOCTOR")
        r["second_area"] = r["main_area"]

    code, err = run(tamper(tmp_path, "careers.csv", same), capsys)
    assert code == 1
    assert "second_area for CA_DOCTOR must be one of the 10 areas and different from the main area." in err


@pytest.mark.gate("G-03")
def test_repeated_tie_priority_names_both_careers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def repeat(rs: Rows) -> None:
        career(rs, "CA_DENTIST")["tie_priority"] = career(rs, "CA_DOCTOR")["tie_priority"]

    code, err = run(tamper(tmp_path, "careers.csv", repeat), capsys)
    assert code == 1
    assert "is used twice (CA_DOCTOR and CA_DENTIST). It must be unique." in err


@pytest.mark.gate("G-03")
@pytest.mark.parametrize("bad", ["", "abc", "0"])
def test_missing_tie_priority_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], bad: str
) -> None:
    folder = tamper(tmp_path, "careers.csv", lambda rs: career(rs, "CA_DOCTOR").update(tie_priority=bad))
    code, err = run(folder, capsys)
    assert code == 1
    assert "tie_priority is missing or not a whole number for CA_DOCTOR." in err


@pytest.mark.gate("G-03")
def test_duplicate_career_id_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tamper(tmp_path, "careers.csv", lambda rs: career(rs, "CA_DENTIST").update(career_id="CA_DOCTOR"))
    code, err = run(folder, capsys)
    assert code == 1
    assert "CA_DOCTOR appears twice. Every ID must be unique." in err


@pytest.mark.gate("G-03")
def test_only_draft_rows_can_be_loaded(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tamper(tmp_path, "careers.csv", lambda rs: career(rs, "CA_DOCTOR").update(status="approved"))
    code, err = run(folder, capsys)
    assert code == 1
    assert "CA_DOCTOR has status approved. Only draft rows can be loaded" in err
