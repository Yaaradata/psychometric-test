"""Conversation service: the controller + storage + `client_seq` idempotency → `SessionView`.

* In `PAUSED_DISTRESS` every answer is `409 SESSION_PAUSED` with the distress view (C3).
* `client_seq` (ADR-0012): the next number applies the turn; an old number returns the stored
  view with `replayed=true`; a jump is `409 SEQ_GAP`.
* `slot` must equal the current step's slot, else `409 STATE_CONFLICT` with the current view.

`ConversationStore` is the persistence port. `InMemoryConversationStore` backs the tests; the
Postgres store (session / slot_state / turn / profile rows) and the HTTP routes come with the
wiring task, which only has to implement the same three methods.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from app.conversation.controller import Controller
from app.conversation.state import ConversationState, DistressFlag
from app.safety.errors import ApiError
from app.session.clock import Clock
from app.session.views import Progress, SessionView


@dataclass
class Stored:
    state: ConversationState
    last_seq: int = 0
    responses: dict[int, dict[str, Any]] = field(default_factory=dict)
    """client_seq → the view returned for it (the `turn.response` column)."""
    base_seq: int = 0
    """`last_seq` as loaded: the Postgres store writes only if it is still this value."""


class ConversationStore(Protocol):
    async def load(self, session_id: UUID) -> Stored | None: ...

    async def save(
        self,
        session_id: UUID,
        stored: Stored,
        *,
        seq: int | None,
        response: dict[str, Any] | None,
        kind: str = "answer",
        now: datetime | None = None,
    ) -> None:
        """Save the whole state; with `seq`, also record the turn's response. If
        `state.pending_distress_flag` is set, write that `distress_flag` row and clear the field.
        All in one transaction."""


class InMemoryConversationStore:
    def __init__(self) -> None:
        self.rows: dict[UUID, Stored] = {}
        self.distress_flags: list[DistressFlag] = []
        """Written `distress_flag` rows (no session id, like the reviewer view)."""

    async def load(self, session_id: UUID) -> Stored | None:
        found = self.rows.get(session_id)
        if found is None:
            return None
        return Stored(found.state.copy(), found.last_seq, dict(found.responses))

    async def save(
        self,
        session_id: UUID,
        stored: Stored,
        *,
        seq: int | None,
        response: dict[str, Any] | None,
        kind: str = "answer",
        now: datetime | None = None,
    ) -> None:
        copy = Stored(stored.state.copy(), stored.last_seq, dict(stored.responses))
        if copy.state.pending_distress_flag is not None:
            self.distress_flags.append(copy.state.pending_distress_flag)
            copy.state.pending_distress_flag = None
        if seq is not None and response is not None:
            copy.responses[seq] = response
            copy.last_seq = seq
        self.rows[session_id] = copy


class ConversationService:
    def __init__(self, store: ConversationStore, controller: Controller, clock: Clock) -> None:
        self._store = store
        self._ctl = controller
        self._clock = clock

    async def start(self, session_id: UUID, release: str) -> SessionView:
        stored = Stored(ConversationState(release=release))
        await self._store.save(session_id, stored, seq=None, response=None)
        return self.view(stored, expires_at=self._clock())

    async def _load(self, session_id: UUID) -> Stored:
        stored = await self._store.load(session_id)
        if stored is None:
            raise ApiError(401, "UNAUTHENTICATED")
        return stored

    async def me(self, session_id: UUID, *, expires_at: datetime) -> SessionView:
        """GET /sessions/me. Arms "continue" after a self_harm pause (C3)."""
        stored = await self._load(session_id)
        armed = self._ctl.on_get(stored.state)
        if armed is not stored.state:
            stored.state = armed
            await self._store.save(session_id, stored, seq=None, response=None)
        return self.view(stored, expires_at=expires_at)

    async def answer(
        self,
        session_id: UUID,
        *,
        client_seq: int,
        slot: str,
        input: Literal["tap", "text", "skip"],
        value: str | int | list[str] | None = None,
        text: str | None = None,
        expires_at: datetime,
    ) -> SessionView:
        stored = await self._load(session_id)
        replay = self._replay(stored, client_seq, expires_at)
        if replay is not None:
            return replay
        if stored.state.state == "PAUSED_DISTRESS":
            raise self._conflict("SESSION_PAUSED", stored, expires_at)
        try:
            new = await self._ctl.answer(
                session_id,
                stored.state,
                slot=slot,
                input=input,
                value=value,
                text=text,
                now=self._clock(),
            )
        except ApiError as exc:
            if exc.status == 409:
                raise self._conflict(exc.code, stored, expires_at) from None
            raise
        return await self._commit(session_id, stored, new, client_seq, expires_at)

    async def distress_resume(
        self,
        session_id: UUID,
        *,
        client_seq: int,
        choice: Literal["continue", "start_fresh", "later"],
        expires_at: datetime,
    ) -> SessionView:
        """`start_fresh` raises `StartFresh` for the session service (new session, old revoked)."""
        stored = await self._load(session_id)
        replay = self._replay(stored, client_seq, expires_at)
        if replay is not None:
            return replay
        try:
            new = self._ctl.distress_resume(stored.state, choice, self._clock())
        except ApiError as exc:
            raise self._conflict(exc.code, stored, expires_at) from None
        return await self._commit(
            session_id, stored, new, client_seq, expires_at, kind="distress_resume"
        )

    async def nudge(self, session_id: UUID, *, expires_at: datetime) -> SessionView:
        """POST /me/nudge: no body, no `client_seq` (the contract has none); the next answer
        carries the usual `last_seq + 1`."""
        stored = await self._load(session_id)
        try:
            new = self._ctl.nudge(stored.state)
        except ApiError as exc:
            if exc.status == 409:
                raise self._conflict(exc.code, stored, expires_at) from None
            raise
        if new is not stored.state:
            stored.state = new
            await self._store.save(
                session_id, stored, seq=None, response=None, kind="nudge", now=self._clock()
            )
        return self.view(stored, expires_at=expires_at)

    async def confirm(
        self,
        session_id: UUID,
        *,
        client_seq: int,
        edits: Sequence[tuple[str, Any]] = (),
        idea_career_id: str | None = None,
        done: bool = False,
        expires_at: datetime,
    ) -> SessionView:
        """POST /sessions/me/confirm (FR-20). Same `client_seq` rules as answers. The response is
        the updated card, or with `done=true` the first quiz step (state QUIZ)."""
        stored = await self._load(session_id)
        replay = self._replay(stored, client_seq, expires_at)
        if replay is not None:
            return replay
        if stored.state.state == "PAUSED_DISTRESS":
            raise self._conflict("SESSION_PAUSED", stored, expires_at)
        try:
            new = self._ctl.confirm(
                stored.state, edits=edits, idea_career_id=idea_career_id, done=done
            )
        except ApiError as exc:
            if exc.status == 409:
                raise self._conflict(exc.code, stored, expires_at) from None
            raise
        return await self._commit(session_id, stored, new, client_seq, expires_at, kind="confirm")

    async def _commit(
        self,
        session_id: UUID,
        stored: Stored,
        new: ConversationState,
        client_seq: int,
        expires_at: datetime,
        kind: str = "answer",
    ) -> SessionView:
        stored.state = new
        stored.last_seq = client_seq
        view = self.view(stored, expires_at=expires_at)
        dumped = view.model_dump(mode="json", exclude_none=True)
        await self._store.save(
            session_id, stored, seq=client_seq, response=dumped, kind=kind, now=self._clock()
        )
        return view

    def _replay(self, stored: Stored, seq: int, expires_at: datetime) -> SessionView | None:
        if seq <= stored.last_seq:
            found = stored.responses.get(seq)
            view = (
                SessionView.model_validate(found)
                if found is not None
                else self.view(stored, expires_at=expires_at)
            )
            return view.model_copy(update={"replayed": True})
        if seq != stored.last_seq + 1:
            raise ApiError(409, "SEQ_GAP", {"expected_seq": stored.last_seq + 1})
        return None

    def _conflict(self, code: str, stored: Stored, expires_at: datetime) -> ApiError:
        view = self.view(stored, expires_at=expires_at)
        return ApiError(409, code, {"view": view.model_dump(mode="json", exclude_none=True)})

    def view(self, stored: Stored, *, expires_at: datetime) -> SessionView:
        st = stored.state
        msgs = self._ctl.messages(st)
        return SessionView(
            state=st.state,
            mode=st.mode,
            release=st.release,
            messages=msgs or None,
            step=self._ctl.step(st),
            progress=Progress(questions_used=min(st.questions_used, 12), max_questions=12),
            last_seq=stored.last_seq,
            expires_at=expires_at,
        )
