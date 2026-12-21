"""Anonymous sessions, resume and New student (FR-01..06, ADR-0006, threat model C3/C4).

Rules kept here, not in the router:
* tokens and codes are made only by the server; an unknown or revoked token is 401, never adopted
* 7-day sliding expiry from `last_activity_at`; after it token, code and report are refused (410)
* resume by code never continues by itself: the view says welcome_back until Continue is tapped
* nothing here logs a code or a token
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from opentelemetry import trace

from app.config import Settings
from app.safety.errors import ApiError
from app.session import codes
from app.session.clock import SESSION_TTL, Clock
from app.session.store import SessionRow, SessionStore
from app.session.views import Distress, Progress, SessionView, Step

_tracer = trace.get_tracer("career-guide-api")
_CREATE_TRIES = 5

# Until the conversation, quiz and report modules own their steps (BE6+), "Continue" hands back
# the step that matches the stored state. The slot is whatever `current_slot` holds.
_STATE_STEP = {
    "NEW": "question",
    "STAGE": "question",
    "CLARITY_BEFORE": "clarity",
    "CONVERSATION": "question",
    "CONFIRMATION": "confirmation",
    "QUIZ": "quiz_item",
    "TIE_BREAK": "tie_breaker",
    "REALITY_CHECK": "reality_check",
    "BUILDING": "building",
    "REPORT": "report",
    "DONE": "report",
}


@dataclass(frozen=True)
class Resumed:
    token: str
    view: SessionView


@dataclass(frozen=True)
class Created:
    token: str
    code: str
    view: SessionView
    expires_at: datetime


def expires_at(row: SessionRow) -> datetime:
    return row.last_activity_at + SESSION_TTL


def build_view(row: SessionRow, *, welcome_back: bool) -> SessionView:
    """The SessionView for a row. `welcome_back` is the step on every return (FR-06)."""
    if row.state == "EXPIRED":
        step = Step(kind="expired")
    elif row.state == "PAUSED_DISTRESS":
        step = Step(kind="distress", distress=Distress(level=row.distress_level))
    elif welcome_back:
        step = Step(kind="welcome_back", text="Welcome back. Continue?")
    else:
        step = Step(kind=_STATE_STEP.get(row.state, "question"), slot=row.current_slot)
    return SessionView(
        state=row.state,
        mode=row.mode,
        release=row.release,
        step=step,
        progress=Progress(questions_used=min(row.questions_used, 12), max_questions=12),
        last_seq=row.last_seq,
        expires_at=expires_at(row),
    )


class SessionService:
    def __init__(self, store: SessionStore, settings: Settings, clock: Clock) -> None:
        self._store = store
        self._pepper = settings.resume_code_pepper.get_secret_value()
        self._release = settings.app_release
        self._clock = clock

    def _is_expired(self, row: SessionRow, now: datetime) -> bool:
        return row.state == "EXPIRED" or now > expires_at(row)

    async def create(self) -> Created:
        now = self._clock()
        with _tracer.start_as_current_span("session.create"):
            for _ in range(_CREATE_TRIES):
                token, code = codes.generate_token(), codes.generate_code()
                row = await self._store.create(
                    token_hash=codes.hash_token(token),
                    code_hash=codes.hash_code(self._pepper, code),
                    release=self._release,
                    now=now,
                )
                if row is not None:
                    return Created(
                        token, code, build_view(row, welcome_back=False), expires_at(row)
                    )
        raise ApiError(500, "INTERNAL")

    async def authenticate(self, token: str | None) -> SessionRow:
        """401 for an unknown, revoked or missing token (never adopted); 410 when expired."""
        if not token:
            raise ApiError(401, "UNAUTHENTICATED")
        row = await self._store.by_token(codes.hash_token(token))
        if row is None:
            raise ApiError(401, "UNAUTHENTICATED")
        now = self._clock()
        if self._is_expired(row, now):
            await self._store.mark_expired(row.id, now)
            raise ApiError(410, "SESSION_EXPIRED", {"action": "start_fresh"})
        return row

    async def me(self, token: str | None) -> SessionView:
        row = await self.authenticate(token)
        return build_view(row, welcome_back=True)

    async def resume(self, raw_code: str) -> Resumed:
        code = codes.normalize_code(raw_code)
        if not codes.is_valid_code(code):
            raise ApiError(422, "VALIDATION_ERROR", {"fields": [{"path": "code", "type": "code"}]})
        now = self._clock()
        with _tracer.start_as_current_span("session.resume"):
            row = await self._store.by_code(codes.hash_code(self._pepper, code))
            if row is None:
                raise ApiError(404, "INVALID_CODE")
            if self._is_expired(row, now):
                await self._store.mark_expired(row.id, now)
                raise ApiError(410, "SESSION_EXPIRED", {"action": "start_fresh"})
            token = codes.generate_token()
            await self._store.rotate_token(row.id, codes.hash_token(token), now)
            fresh = replace(row, last_activity_at=now, revoked_at=None)
            return Resumed(token, build_view(fresh, welcome_back=True))

    async def forget(self, token: str | None) -> None:
        """New student. Idempotent: an unknown or already revoked token is fine."""
        if not token:
            return
        row = await self._store.by_token(codes.hash_token(token))
        if row is not None:
            await self._store.revoke(row.id, self._clock())

    async def continue_(self, token: str | None, client_seq: int) -> SessionView:
        row = await self.authenticate(token)
        if row.state == "PAUSED_DISTRESS":
            raise ApiError(
                409,
                "SESSION_PAUSED",
                {
                    "view": build_view(row, welcome_back=False).model_dump(
                        mode="json", exclude_none=True
                    )
                },
            )
        now = self._clock()
        if client_seq == row.last_seq + 1 and await self._store.advance(row.id, now, client_seq):
            fresh = replace(row, last_activity_at=now, last_seq=client_seq)
            return build_view(fresh, welcome_back=False)
        # Not the next number, or a concurrent request took it: re-read and decide.
        current = await self._store.by_token(codes.hash_token(token or ""))
        if current is None:
            raise ApiError(401, "UNAUTHENTICATED")
        if client_seq <= current.last_seq:  # replay (ADR-0012): same view, no change
            view = build_view(current, welcome_back=False)
            return view.model_copy(update={"replayed": True})
        raise ApiError(409, "SEQ_GAP", {"expected_seq": current.last_seq + 1})
