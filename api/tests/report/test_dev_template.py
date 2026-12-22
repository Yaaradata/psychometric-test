"""The bundled report sheet used when a local KB has no `report_template` rows."""

from __future__ import annotations

import pytest

from app.report.template import TemplateError
from app.routers.report import DEV_TEMPLATE, report_templates
from tests.report.conftest import TEMPLATE_SHEET


def test_bundled_sheet_is_the_approved_sheet() -> None:
    # Line endings differ by checkout (autocrlf); the content must not.
    assert DEV_TEMPLATE.read_bytes().splitlines() == TEMPLATE_SHEET.read_bytes().splitlines()


def test_empty_kb_table_uses_the_bundled_sheet_when_the_fallback_is_on() -> None:
    t = report_templates((), True)
    assert {r.part for r in t.rows} >= {1, 2, 4, 5, 6, 7}


def test_empty_kb_table_is_an_error_without_the_fallback() -> None:
    with pytest.raises(TemplateError):
        report_templates((), False)
