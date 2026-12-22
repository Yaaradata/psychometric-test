"""`Report.pathways` and `Report.interest_scores` for the report response (S9, YAA-157).

Both are resolved from the container and the profile against the approved KB snapshot only
(AC-44). An ID that is not in the snapshot is dropped, as `build_report_doc` does. Step text goes
through the report guardrails: no HTML, and the fixed exam dates line after any exam name.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from typing import Any

from app.report.doc import SnapshotLike, _index
from app.report.words import AREA_LABELS
from app.safety.guardrails import GuardrailRules, insert_exam_dates_line

_TAG = re.compile(r"<[^>]*>")


def plain_text(text: str) -> str:
    """Strip tags and decode entities, so the client never receives markup."""
    return html.unescape(_TAG.sub("", text)).replace("<", "").replace(">", "").strip()


def resolve_pathways(
    container: Mapping[str, Any],
    snapshot: SnapshotLike,
    rules: GuardrailRules,
    *,
    area_labels: Mapping[str, str] = AREA_LABELS,
) -> dict[str, Any]:
    careers = _index(snapshot, "careers")
    steps = _index(snapshot, "pathway_steps")

    def one(cid: str, ids: Any) -> dict[str, Any] | None:
        if cid not in careers:
            return None
        area = str(careers[cid].get("main_area") or "")
        rows = [steps[i] for i in ids if i in steps]
        return {
            "career_id": cid,
            "title": str(careers[cid]["title"]),
            "area": area_labels.get(area, area),
            "steps": [
                {
                    "title": plain_text(str(r["title"])),
                    "text": insert_exam_dates_line(plain_text(str(r["text"])), rules.exam_names),
                    "exam_dates": bool(_ids(r.get("exam_ids"))),
                }
                for r in rows
            ],
        }

    main = one(str(container["main_career_id"]), container.get("steps", ()))
    if main is None:  # the contract requires `main`; an unknown main career is a server bug
        raise ValueError(f"main career {container['main_career_id']!r} is not in the KB snapshot")
    alts = [
        p
        for cid, sids in zip(
            container.get("alt_career_ids", ()), container.get("alt_steps", ()), strict=False
        )
        if (p := one(str(cid), sids)) is not None
    ]
    return {"main": main, "alternatives": alts}


def _ids(v: Any) -> list[str]:
    if not v:
        return []
    if isinstance(v, str):
        return [x for x in v.split("|") if x.strip()]
    return [str(x) for x in v if str(x).strip()]


def interest_scores(
    profile: Mapping[str, Any], *, area_labels: Mapping[str, str] = AREA_LABELS
) -> list[dict[str, Any]]:
    scores = profile.get("interest_scores") or {}
    rows = [
        {
            "area": str(a),
            "name": area_labels.get(str(a), str(a)),
            "score": max(0, min(100, round(s))),
        }
        for a, s in scores.items()
    ]
    return sorted(rows, key=lambda r: (-r["score"], r["area"]))
