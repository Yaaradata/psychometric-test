"""Test rig for the conversation controller: FakeGateway, in-memory store, a clock you can move."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from app.ai.fake import FakeGateway
from app.ai.prompts import Prompt, prompt_sha
from app.conversation.ai import ConversationAi, Snippet
from app.conversation.controller import Controller
from app.conversation.service import ConversationService, InMemoryConversationStore
from app.conversation.slots import Catalogue
from app.safety.masker import MaskedText
from app.session.views import SessionView

T0 = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
EXPIRES = T0 + timedelta(days=7)


def prompt(job: str) -> Prompt:
    system, schema = f"{job} test prompt", {"type": "object"}
    return Prompt(job, "1.0", system, schema, prompt_sha(system, schema))


class MovableClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def move(self, **kw: float) -> None:
        self.now += timedelta(**kw)


def word(slot: str, text: str) -> dict[str, Any]:
    return {"slot": slot, "text": text}


def understand(
    kind: str = "answer",
    items: Sequence[tuple[str, Any, float]] = (),
    reply: str | None = None,
    distress: str = "none",
    kb_ids_used: Sequence[str] = (),
) -> dict[str, Any]:
    return {
        "kind": kind,
        "items": [{"slot": s, "value": v, "confidence": c} for s, v, c in items],
        "reply": reply,
        "distress": distress,
        "suggested_career_ids": [],
        "kb_ids_used": list(kb_ids_used),
    }


NEET = Snippet(
    "EX_NEET_UG", "exam", "NEET-UG",
    "NEET-UG is the national entrance exam for MBBS, BDS and AYUSH courses.",
)  # fmt: skip


def neet_snippets(text: MaskedText) -> Sequence[Snippet]:
    return [NEET] if "neet" in text.lower() else []


@dataclass
class Rig:
    svc: ConversationService
    fake: FakeGateway
    store: InMemoryConversationStore
    clock: MovableClock
    ctl: Controller
    sid: UUID = field(default_factory=uuid4)
    seq: int = 0
    view: SessionView | None = None
    shown: list[str] = field(default_factory=list)
    """Every question slot shown, in order (re-asks included)."""

    async def start(self, release: str = "R1") -> SessionView:
        self.view = await self.svc.start(self.sid, release)
        return self.view

    async def send(
        self,
        slot: str | None = None,
        input: str = "tap",
        value: Any = None,
        text: str | None = None,
    ) -> SessionView:
        assert self.view is not None
        try:
            self.view = await self.svc.answer(
                self.sid,
                client_seq=self.seq + 1,
                slot=slot if slot is not None else str(self.view.step.slot),
                input=input,  # type: ignore[arg-type]
                value=value,
                text=text,
                expires_at=EXPIRES,
            )
        except Exception:
            raise  # a refused request does not use its client_seq
        self.seq += 1
        if self.view.step.kind == "question" and self.view.step.slot:
            self.shown.append(self.view.step.slot)
        return self.view

    async def tap(self, value: Any) -> SessionView:
        return await self.send(input="tap", value=value)

    async def type(self, text: str) -> SessionView:
        return await self.send(input="text", text=text)

    async def confirm(
        self, edits: Sequence[tuple[str, Any]] = (), idea: str | None = None, done: bool = False
    ) -> SessionView:
        self.view = await self.svc.confirm(
            self.sid, client_seq=self.seq + 1, edits=edits, idea_career_id=idea, done=done,
            expires_at=EXPIRES,
        )  # fmt: skip
        self.seq += 1
        return self.view

    async def skip(self) -> SessionView:
        return await self.send(input="skip")

    async def to_conversation(self, stage: str = "studying_12th") -> SessionView:
        await self.start("R2" if stage in ("college_1_3", "final_year") else "R1")
        await self.tap(stage)
        return await self.skip()  # the clarity tap

    async def state(self) -> Any:
        stored = await self.store.load(self.sid)
        assert stored is not None
        return stored.state

    def first_option(self) -> Any:
        assert self.view is not None and self.view.step.options
        first = self.view.step.options[0].value
        return [first] if self.view.step.multi else first


def make(
    *,
    jobs: Sequence[str] = ("understand",),
    snippets: Callable[[MaskedText], Sequence[Snippet]] = lambda _t: (),
    call_cap: int = 20,
    **extra: Any,
) -> Rig:
    """`extra` goes to the Controller (matcher, rules, distress_terms, first_quiz_step, ...)."""
    fake = FakeGateway()
    store = InMemoryConversationStore()
    clock = MovableClock()
    ctl = Controller(
        Catalogue(),
        ConversationAi(fake, {j: prompt(j) for j in jobs}),
        snippets=snippets,
        call_cap=call_cap,
        **extra,
    )
    return Rig(ConversationService(store, ctl, clock), fake, store, clock, ctl)
