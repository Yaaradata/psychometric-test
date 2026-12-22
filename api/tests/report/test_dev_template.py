"""The bundled report sheet used when a local KB has no `report_template` rows."""

from __future__ import annotations

import pytest

from app.report.template import TemplateError
from app.routers.report import DEV_TEMPLATE, report_templates
from tests.report.conftest import TEMPLATE_SHEET


def test_bundled_sheet_is_the_approved_sheet() -> None:
    # Line endings differ by checkout (autocrlf); the content must not.
    assert DEV_TEMPLATE.read_bytes().splitlines() == TEMPLATE_SHEET.read_bytes().splitlines()


@pytest.mark.parametrize("env", ["dev", "test"])
def test_empty_kb_table_uses_the_bundled_sheet_locally(env: str) -> None:
    t = report_templates((), env)
    assert {r.part for r in t.rows} >= {1, 2, 4, 5, 6, 7}


def test_empty_kb_table_is_still_an_error_in_prod() -> None:
    with pytest.raises(TemplateError):
        report_templates((), "prod")
