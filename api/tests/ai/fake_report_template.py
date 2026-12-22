"""Stand-in for BE12's template report (YAA-70, not merged yet). Replace with the real
`app.report` template filler when it lands; `run_report` only needs a `() -> parts` callable."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.ai.jobs.report import PARTS, Part


def fake_template(doc: Mapping[str, Any]) -> dict[str, Part | None]:
    main = doc["main"]
    parts: dict[str, Part | None] = {
        name: Part(text=f"[template {name}]", ids_used=[]) for name in PARTS
    }
    parts["part4"] = Part(
        text=f"Your main pathway is {main['title']}.", ids_used=[main["career_id"]]
    )
    if doc.get("idea") is None:
        parts["part3"] = None
    if doc.get("semester_plan") is None:
        parts["semester_plan"] = None
    return parts
