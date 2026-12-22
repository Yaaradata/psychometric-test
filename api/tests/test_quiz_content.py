"""The bundled quiz CSVs must stay equal to the prototype's, whose results the fixtures pin."""

from pathlib import Path

import pytest

from app.quiz.content import _DIR

PROTO = Path(__file__).resolve().parents[2] / "prototype" / "data"


@pytest.mark.skipif(not PROTO.exists(), reason="prototype/ is not in this checkout")
@pytest.mark.parametrize("name", ["interest_items.csv", "tie_breakers.csv"])
def test_bundled_csv_equals_prototype(name: str) -> None:
    assert (_DIR / name).read_bytes() == (PROTO / name).read_bytes()
