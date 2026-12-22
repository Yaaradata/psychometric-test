"""Safety fixtures: the KB sheets on main (content/wave1) and the prototype's distress corpus."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.safety import distress
from app.safety.guardrails import GuardrailRules

ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "content" / "wave1"
CORPUS = ROOT / "prototype" / "tests"


def lines(name: str) -> list[str]:
    return (CORPUS / name).read_text(encoding="utf-8").strip().splitlines()


@pytest.fixture(scope="session")
def terms() -> tuple[distress.DistressTerm, ...]:
    return distress.load_terms_csv(KB / "distress_terms.csv")


@pytest.fixture(scope="session")
def banned() -> tuple[str, ...]:
    with open(KB / "banned_phrases.csv", encoding="utf-8", newline="") as fh:
        return tuple(r["phrase"] for r in csv.DictReader(fh))


@pytest.fixture(scope="session")
def rules(banned: tuple[str, ...]) -> GuardrailRules:
    return GuardrailRules(banned_phrases=banned)
