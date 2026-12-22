"""Builds the conversation service for the routes from the approved KB snapshot.

Everything the controller needs from the KB (distress terms, banned phrases, exam names, the
distress screen text) is read from the current `KbSnapshot` and cached per snapshot version, so a
KB approval takes effect on the next request without a restart. Tests put a ready
`ConversationService` on `app.state.conversation_service` and nothing here runs.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from fastapi import Request

from app.ai import wiring as ai_wiring
from app.conversation.ai import ConversationAi, Snippet
from app.conversation.controller import Controller
from app.conversation.service import ConversationService, ConversationStore
from app.conversation.slots import Catalogue
from app.db.student import student_engine
from app.kb.read.service import KbReadService
from app.kb.read.snapshot import KbSnapshot
from app.kb.read.source import PgKbSource
from app.safety.distress import DistressTerm
from app.safety.guardrails import GuardrailRules
from app.safety.masker import MaskedText
from app.session.clock import utcnow

_MAX_SNIPPET_WORDS = 60


def kb_service(request: Request) -> KbReadService:
    """One KB read service per app, built on first use (no connection at startup)."""
    state = request.app.state
    if getattr(state, "kb_service", None) is None:
        release = state.settings.app_release
        state.kb_service = KbReadService(PgKbSource(student_engine(request), release), release)
    return state.kb_service  # type: ignore[no-any-return]


def distress_terms(snap: KbSnapshot) -> tuple[DistressTerm, ...]:
    return tuple(
        DistressTerm(str(r["term"]), r["level"])
        for r in snap.table("distress_terms")
        if r.get("term")
    )


def guardrail_rules(snap: KbSnapshot) -> GuardrailRules:
    """Banned phrases, exam names, titles and the exam `used_for` phrases of one snapshot."""
    banned = tuple(str(r["phrase"]) for r in snap.table("banned_phrases") if r.get("phrase"))
    names: list[str] = []
    index: dict[str, str] = {}
    exams = snap.table("entrance_exams")
    for r in exams:
        n = str(r["name"]).strip()
        if r.get("kind") == "exam":
            first = n.split()[0]
            for x in (
                n,
                n.split(" (")[0].strip(),
                first if first.isupper() and len(first) >= 3 else "",
            ):
                if x and x not in names:
                    names.append(x)
        index[n] = str(r["id"])
    for r in snap.table("careers"):
        index[str(r["title"])] = str(r["id"])
    for r in snap.table("courses"):
        index[str(r["name"])] = str(r["id"])
    used_for = tuple(str(r["used_for"]) for r in exams if r.get("used_for"))
    return GuardrailRules(
        banned_phrases=banned, exam_names=tuple(names), title_index=index, kb_phrases=used_for
    )


def distress_copy(snap: KbSnapshot) -> dict[str, tuple[str | None, str | None]]:
    """level → (pause text, helpline block) from the approved distress screen rows."""
    out: dict[str, dict[str, str]] = {}
    for r in snap.table("distress_screen_text"):
        out.setdefault(str(r["level"]), {})[str(r["part"])] = str(r["text"])
    return {lv: (parts.get("pause_text"), parts.get("helpline_block")) for lv, parts in out.items()}


def snippet_finder(snap: KbSnapshot) -> Any:
    """Picks up to 3 approved exam/course/career rows named in a masked text (≤ 60 words each)."""
    rows: list[tuple[re.Pattern[str], Snippet]] = []
    for table, kind, name_col, text_cols in (
        ("entrance_exams", "exam", "name", ("student_answer", "used_for")),
        ("careers", "career", "title", ("what_the_work_is",)),
    ):
        for r in snap.table(table):
            name = str(r.get(name_col) or "")
            body = next((str(r[c]) for c in text_cols if r.get(c)), "")
            if not name or not body:
                continue
            words = body.split()[:_MAX_SNIPPET_WORDS]
            rx = re.compile(
                rf"(?<![A-Za-z0-9]){re.escape(name.split(' (')[0])}(?![A-Za-z0-9])", re.I
            )
            rows.append((rx, Snippet(str(r["id"]), kind, name, " ".join(words))))  # type: ignore[arg-type]

    def find(text: MaskedText) -> Sequence[Snippet]:
        return [s for rx, s in rows if rx.search(str(text))][:3]

    return find


def build_controller(request: Request, snap: KbSnapshot) -> Controller:
    state = request.app.state
    gw = ai_wiring.gateway(state)
    ai = ConversationAi(gw, state.prompts)
    return Controller(
        Catalogue(),
        ai,
        distress_terms=distress_terms(snap),
        snippets=snippet_finder(snap),
        rules=guardrail_rules(snap),
        call_cap=state.settings.ai_call_cap,
        distress_copy=distress_copy(snap),
        career_titles={str(r["id"]): str(r["title"]) for r in snap.table("careers")},
    )


async def conversation_service(
    request: Request, make_store: Callable[[], ConversationStore]
) -> ConversationService:
    """Per request: the controller is cached per KB snapshot version on `app.state`."""
    state = request.app.state
    fixed = getattr(state, "conversation_service", None)
    if fixed is not None:
        return fixed  # type: ignore[no-any-return]
    snap = await kb_service(request).current()
    cache: dict[int, Controller] = state.__dict__.setdefault("_controllers", {})
    ctl = cache.get(snap.version)
    if ctl is None:
        cache.clear()
        ctl = cache[snap.version] = build_controller(request, snap)
    return ConversationService(make_store(), ctl, utcnow)


__all__ = ["conversation_service", "kb_service"]
