"""The report through the real wiring: ReportService -> run_report -> SessionReportGateway ->
AiGateway -> a fake HTTP transport. A finished session must write an `ai_call` row with
job=report and give `source = ai` when the fake model answers well (YAA-202)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.ai.prompts import load_prompts
from app.builder import build
from app.config import Settings
from app.report.doc import build_report_doc
from app.report.service import ReportContext, ReportService
from app.report.store import ReportInputs
from app.report.template import fill_template
from app.session.store import SessionRow
from tests.builder.conftest import golden
from tests.conftest import REQUIRED
from tests.gateway.rig import Rig, reply
from tests.report.test_routes import MemStore

PROMPTS = Path(__file__).resolve().parents[3] / "prompts"


def _model_reply(snapshot: Any, templates: Any, rules: Any, inp: ReportInputs) -> dict[str, Any]:
    doc = build_report_doc(
        build(inp.profile, snapshot).container, inp.profile, snapshot,
        unknown_slots=inp.unknown_slots, student_questions=inp.student_questions,
    )  # fmt: skip
    tpl = fill_template(doc, templates, rules)
    return {k: (None if p is None else {"text": p.text, "ids_used": list(p.ids_used)})
            for k, p in tpl.items()}  # fmt: skip


async def _make(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: Any,
    templates: Any,
    rules: Any,
    questions: list[str],
    *,
    answer: bool = True,
    prompts_dir: Path = PROMPTS,
) -> tuple[dict[str, Any], Rig]:
    for name in REQUIRED:
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.setenv("APP_ENV", "test")
    rig = Rig(Settings(_env_file=None))
    inp = ReportInputs(golden("divya")["input"]["profile"], [], questions)
    if answer:
        rig.script.append(reply(_model_reply(snapshot, templates, rules, inp)))
    sid = rig.session()
    store = MemStore()
    store.profiles[sid] = inp
    prompt = load_prompts(prompts_dir)["report"]

    async def ctx() -> ReportContext:
        return ReportContext(
            snapshot=snapshot, kb_version=1, rules=rules, templates=templates,
            test_version="t", gateway=rig.gateway, prompt=prompt,
        )  # fmt: skip

    now = datetime.now(UTC)
    row = SessionRow(sid, "BUILDING", "ai", "r1", None, 0, 0, None, now, now, None)
    return {"body": await ReportService(store, ctx).build(row, now)}, rig


@pytest.mark.parametrize("questions", [[], ["Is NEET hard?"]])
async def test_finished_session_writes_a_report_ai_call_row(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: Any,
    templates: Any,
    rules: Any,
    questions: list[str],
) -> None:
    out, rig = await _make(monkeypatch, snapshot, templates, rules, questions)
    assert out["body"]["source"] == "ai"
    rows = [r for r in rig.store.rows if r.job == "report"]
    assert len(rows) == 1 and rows[0].status == "ok" and rows[0].fallback == "none"
    assert out["body"]["questions"] == questions
    assert len(rig.requests) == 1


async def test_a_failing_ai_is_logged_with_its_class_and_counted(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: Any,
    templates: Any,
    rules: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.report import writer

    before = writer.AI_FALLBACKS.get("RuntimeError", 0)
    inp = ReportInputs(golden("divya")["input"]["profile"], [], ["my phone is 9876543210"])
    doc = build_report_doc(
        build(inp.profile, snapshot).container, inp.profile, snapshot,
        student_questions=inp.student_questions,
    )  # fmt: skip

    async def boom(d: Any, t: Any) -> Any:
        raise RuntimeError("secret student text 9876543210")

    with caplog.at_level("WARNING", logger="app.report.writer"):
        b = await writer.write_report(doc, templates=templates, rules=rules, ai=boom)
    assert b.source == "template"
    assert writer.AI_FALLBACKS["RuntimeError"] == before + 1
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "RuntimeError" in text and "9876543210" not in text


async def test_report_prompt_comes_from_the_prompts_dir_not_the_source_tree(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: Any,
    templates: Any,
    rules: Any,
    tmp_path: Path,
) -> None:
    """The image keeps prompts/ at /srv/prompts, not next to the source (YAA-202)."""
    import shutil

    moved = tmp_path / "srv-prompts"
    shutil.copytree(PROMPTS, moved)
    monkeypatch.chdir(tmp_path)
    out, rig = await _make(monkeypatch, snapshot, templates, rules, [], prompts_dir=moved)
    assert out["body"]["source"] == "ai"
    assert [r.job for r in rig.store.rows] == ["report"]


def test_no_job_derives_its_prompt_path_from_file() -> None:
    src = Path(__file__).resolve().parents[2] / "app"
    bad = [p.name for p in src.rglob("*.py") if "system.md" in p.read_text(encoding="utf-8")
           and p.name != "prompts.py"]  # fmt: skip
    assert bad == []
