"""The quiz answer batch (FR-30..33, FR-02, ADR-0012).

Answers are applied in `client_seq` order. A number at or below the session's `last_seq` is a
replay: it is skipped and nothing is saved twice. The next number is applied; a higher one is a
gap (409 SEQ_GAP). Each answer must be for the step the server is on (409 STATE_CONFLICT with the
current view otherwise). The server, not the client, decides the next step.

Reality check, top-ranked fallback: needs the career ranking (matching module). Until it is
wired in (`CareerRanker`), only the idea career can pick the set; with no idea the check is skipped.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Protocol
from uuid import UUID

from opentelemetry import trace

from app.quiz import engine
from app.quiz.content import TIE_QUESTION, QuizContent, QuizItem, load_content
from app.quiz.flow import Next, RcQuestion, next_step, tie_results
from app.quiz.store import QuizStore, ScoreRow, StoredAnswer
from app.safety.errors import ApiError
from app.session.clock import Clock
from app.session.service import SessionService, build_view, expires_at
from app.session.store import SessionRow
from app.session.views import Option, Progress, SessionView, Step

_tracer = trace.get_tracer("career-guide-api")
_QUIZ_STATES = {"QUIZ", "TIE_BREAK", "REALITY_CHECK"}
_STATE_OF = {
    "quiz_item": "QUIZ", "tie_breaker": "TIE_BREAK", "reality_check": "REALITY_CHECK",
    "done": "BUILDING",
}  # fmt: skip
_RC_OPTIONS = [
    Option(value=c, label=lab)
    for c, lab in (("yes", "Yes"), ("not_sure", "Not sure"), ("no", "No"))
]


class CareerRanker(Protocol):
    async def top_career(self, answers: Mapping[str, str], order: Sequence[str]) -> str | None:
        """The top-ranked career for these answers (areas best first), None if there is none."""


class NoRanker:
    """Stand-in until the matching module (BE8) provides the ranking."""

    async def top_career(self, answers: Mapping[str, str], order: Sequence[str]) -> str | None:
        return None


@dataclass(frozen=True)
class AnswerIn:
    client_seq: int
    item_id: str
    value: str


class _Lookup:
    """Reads that do not change inside one batch: the idea career and each career's set."""

    def __init__(self, store: QuizStore) -> None:
        self._store = store
        self._idea: tuple[str | None] | None = None
        self._sets: dict[str, list[RcQuestion]] = {}

    async def idea(self, session_id: UUID) -> str | None:
        if self._idea is None:
            self._idea = (await self._store.idea_career(session_id),)
        return self._idea[0]

    async def rc_set(self, career_id: str) -> list[RcQuestion]:
        if career_id not in self._sets:
            self._sets[career_id] = await self._store.reality_set(career_id)
        return self._sets[career_id]


def first_quiz_step(content: QuizContent | None = None) -> Step:
    """The first quiz item as a step, needing no session or store (the conversation wiring)."""
    c = content or load_content()
    n = next_step(c, {}, idea_career=None, top_career=None, rc_sets={})
    it = next(i for i in c.items if i.item_id == n.item_id)
    return Step(
        kind="quiz_item", item_id=it.item_id, text=it.text,
        options=[Option(value=v, label=lab) for v, lab in it.options],
    )  # fmt: skip


class QuizService:
    def __init__(
        self,
        sessions: SessionService,
        store: QuizStore,
        clock: Clock,
        ranker: CareerRanker | None = None,
        content: QuizContent | None = None,
    ) -> None:
        self._sessions = sessions
        self._store = store
        self._clock = clock
        self._ranker = ranker or NoRanker()
        self._content = content or load_content()
        self._by_id = {i.item_id: i for i in self._content.items}

    # ------------------------------------------------------------------ steps
    def first_step(self) -> Step:
        """The first quiz step, for the view "Looks right" returns (BE11 confirm, done=true)."""
        return first_quiz_step(self._content)

    async def _next(self, row: SessionRow, answers: Mapping[str, str], look: _Lookup) -> Next:
        idea = await look.idea(row.id)
        sets = {idea: await look.rc_set(idea)} if idea else {}
        n = next_step(self._content, answers, idea_career=idea, top_career=None, rc_sets=sets)
        if n.kind == "done" and not sets.get(idea or ""):
            scores = engine.score_areas([i.engine for i in self._content.items], answers).score
            order = engine.order_areas(scores, tie_results(answers))
            top = await self._ranker.top_career(answers, order)
            if top:
                sets[top] = await look.rc_set(top)
                n = next_step(
                    self._content, answers, idea_career=idea, top_career=top, rc_sets=sets
                )
        return n

    def _score_rows(self, answers: Mapping[str, str]) -> list[ScoreRow]:
        s = engine.score_areas([i.engine for i in self._content.items], answers)
        results = tie_results(answers)
        order = engine.order_areas(s.score, results)
        worth = set(engine.worth_exploring(s.never, engine.top_areas(s.score, order)))
        flags = engine.tie_flags(engine.tie_plan(s.score))
        return [
            ScoreRow(
                a,
                s.raw[a],
                s.max[a],
                s.score[a],
                engine.band_of(s.score[a]),
                order.index(a) + 1,
                a in worth,
                flags.get(a),
            )  # fmt: skip
            for a in engine.AREAS
        ]

    def _step(self, n: Next) -> Step:
        if n.kind == "quiz_item":
            it = self._by_id[n.item_id or ""]
            return Step(
                kind="quiz_item", item_id=it.item_id, text=it.text,
                options=[Option(value=c, label=lab) for c, lab in it.options],
            )  # fmt: skip
        if n.kind == "tie_breaker" and n.pair:
            ties = self._content.tie_statements
            a, b = n.pair
            return Step(
                kind="tie_breaker", item_id=n.item_id, text=TIE_QUESTION,
                options=[Option(value="a", label=ties[a]), Option(value="b", label=ties[b])],
            )  # fmt: skip
        if n.kind == "reality_check":
            return Step(
                kind="reality_check", item_id=n.item_id, career_id=n.career_id, text=n.text,
                options=_RC_OPTIONS,
            )  # fmt: skip
        return Step(kind="building")

    def _view(self, row: SessionRow, answers: Mapping[str, str], n: Next) -> SessionView:
        done = sum(1 for i in self._content.items if i.item_id in answers)
        return SessionView(
            state=row.state,
            mode=row.mode,
            release=row.release,
            step=self._step(n),
            progress=Progress(
                questions_used=min(row.questions_used, 12),
                max_questions=12,
                quiz_done=done,
                quiz_total=len(self._content.items),
            ),  # fmt: skip
            last_seq=row.last_seq,
            expires_at=expires_at(row),
        )

    def _validate(self, a: AnswerIn, n: Next) -> tuple[str, str | None, int | None]:
        """(kind, area, points) for an answer to the current step, or the right error."""
        if a.item_id != n.item_id:
            raise ApiError(409, "STATE_CONFLICT")
        item: QuizItem | None = self._by_id.get(a.item_id)
        if n.kind == "quiz_item" and item:
            if a.value not in {c for c, _ in item.options}:
                raise _bad_value(a)
            points = engine.ACTIVITY_POINTS[a.value] if item.kind == "activity" else None
            return item.kind, item.area, points
        allowed = {"tie_breaker": {"a", "b"}, "reality_check": {"yes", "not_sure", "no"}}
        if a.value not in allowed.get(n.kind, set()):
            raise _bad_value(a)
        return n.kind, None, None

    async def current(self, token: str | None) -> SessionView:
        """The view of the current quiz step (the first one right after confirmation)."""
        row = await self._sessions.authenticate(token)
        look = _Lookup(self._store)
        stored = {a.item_id: a.value for a in await self._store.answers(row.id)}
        return self._view(row, stored, await self._next(row, stored, look))

    # ------------------------------------------------------------------ profile
    async def profile_part(self, session_id: UUID) -> dict[str, Any]:
        """The quiz part of the structured profile (spec 5.2) from the saved answers: interest
        scores and ranking, top and worth-exploring areas, strengths and the reality check."""
        saved = await self._store.answers(session_id)  # answered order (client_seq)
        answers = {a.item_id: a.value for a in saved}
        s = engine.score_areas([i.engine for i in self._content.items], answers)
        order = engine.order_areas(s.score, tie_results(answers))
        top = engine.top_areas(s.score, order)
        plan = engine.tie_plan(s.score)
        out: dict[str, Any] = {
            "interest_scores": dict(s.score),
            "interest_ranking": order,
            "interests_wide": bool(plan and plan.wide),
            "worth_exploring": engine.worth_exploring(s.never, top),
            "top_areas": top,
            "strengths": dict(s.strengths),
        }
        rc = {a.item_id: a.value for a in saved if a.kind == "reality_check"}
        if rc:
            look = _Lookup(self._store)
            for career in (
                await look.idea(session_id),
                await self._ranker.top_career(answers, order),
            ):
                ids = {q.question_id for q in await look.rc_set(career)} if career else set()
                if career and set(rc) <= ids:
                    out["reality_check"] = {"career_id": career, "answers": rc}
                    break
        return out

    # ------------------------------------------------------------------ batch
    async def submit(self, token: str | None, batch: Sequence[AnswerIn]) -> SessionView:
        row = await self._sessions.authenticate(token)
        seqs = [a.client_seq for a in batch]
        if len(set(seqs)) != len(seqs):
            raise ApiError(
                422, "VALIDATION_ERROR", {"fields": [{"path": "answers", "type": "dup"}]}
            )
        if row.state == "PAUSED_DISTRESS":
            raise ApiError(409, "SESSION_PAUSED", _view_details(row))
        if row.state not in _QUIZ_STATES:
            raise ApiError(409, "STATE_CONFLICT", _view_details(row))
        with _tracer.start_as_current_span("quiz.submit") as span:
            span.set_attribute("quiz.batch_size", len(batch))
            look = _Lookup(self._store)
            stored = {a.item_id: a.value for a in await self._store.answers(row.id)}
            applied = 0
            for a in sorted(batch, key=lambda x: x.client_seq):
                row, stored, took = await self._apply(token, row, stored, a, look)
                applied += took
            span.set_attribute("quiz.applied", applied)
            span.set_attribute("quiz.replayed", applied == 0)
            view = self._view(row, stored, await self._next(row, stored, look))
            return view.model_copy(update={"replayed": True}) if applied == 0 else view

    async def _apply(
        self, token: str | None, row: SessionRow, stored: dict[str, str], a: AnswerIn, look: _Lookup
    ) -> tuple[SessionRow, dict[str, str], bool]:
        if a.client_seq <= row.last_seq:  # replay (ADR-0012): saved already, save nothing
            return row, stored, False
        if a.client_seq != row.last_seq + 1:
            raise ApiError(409, "SEQ_GAP", {"expected_seq": row.last_seq + 1})
        before = await self._next(row, stored, look)
        try:
            kind, area, points = self._validate(a, before)
        except ApiError as e:
            if e.code != "STATE_CONFLICT" or e.details:
                raise
            view = self._view(row, stored, before)  # earlier answers in the batch are saved
            raise ApiError(
                409, "STATE_CONFLICT", {"view": view.model_dump(mode="json", exclude_none=True)}
            ) from e
        after_answers = {**stored, a.item_id: a.value}
        after = await self._next(row, after_answers, look)
        leaving_interest = before.kind in ("quiz_item", "tie_breaker") and after.kind not in (
            "quiz_item", "tie_breaker",
        )  # fmt: skip
        state = _STATE_OF[after.kind]
        now = self._clock()
        ok = await self._store.save(
            row.id, now, StoredAnswer(a.item_id, kind, area, a.value, points, a.client_seq),
            from_state=row.state, state=state, slot=after.item_id,
            scores=self._score_rows(after_answers) if leaving_interest else None,
        )  # fmt: skip
        if not ok:  # another request took this number: re-read, then replay or gap
            fresh = await self._sessions.authenticate(token)
            if a.client_seq <= fresh.last_seq:
                return fresh, {x.item_id: x.value for x in await self._store.answers(row.id)}, False
            raise ApiError(409, "SEQ_GAP", {"expected_seq": fresh.last_seq + 1})
        new = replace(
            row, state=state, current_slot=after.item_id, last_seq=a.client_seq,
            last_activity_at=now,
        )  # fmt: skip
        return new, after_answers, True


def _view_details(row: SessionRow) -> dict[str, object]:
    view = build_view(row, welcome_back=False)
    return {"view": view.model_dump(mode="json", exclude_none=True)}


def _bad_value(a: AnswerIn) -> ApiError:
    return ApiError(
        422, "VALIDATION_ERROR", {"fields": [{"path": "answers.value", "type": "enum"}]}
    )
