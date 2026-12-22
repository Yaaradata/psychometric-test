"""Quiz routes: GET /api/quiz (cacheable items) and POST /api/sessions/me/quiz (answer batch)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.db.student import student_engine
from app.quiz.content import QUIZ_VERSION, load_content
from app.quiz.service import AnswerIn, QuizService
from app.quiz.store import PgQuizStore
from app.routers.sessions import _body, _err, token_from
from app.routers.sessions import service as session_service
from app.session.clock import utcnow
from app.session.views import SessionView

router = APIRouter()
_NO_STORE = {"Cache-Control": "no-store"}
_ETAG = f'W/"quiz@{QUIZ_VERSION}"'
_CACHE = {"ETag": _ETAG, "Cache-Control": "public, max-age=86400"}

Value = Literal[
    "love", "okay", "not_for_me", "never_tried", "strong", "average", "not_yet",
    "a", "b", "yes", "not_sure", "no",
]  # fmt: skip


class QuizAnswerBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_seq: int = Field(ge=1)
    item_id: str = Field(max_length=64)
    value: Value


class QuizBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: list[QuizAnswerBody] = Field(min_length=1, max_length=40)


class QuizItemOut(BaseModel):
    item_id: str
    kind: str
    area: str
    text: str
    options: list[dict[str, str]]


class QuizOut(BaseModel):
    quiz_version: int
    items: list[QuizItemOut]


def quiz_service(request: Request) -> QuizService:
    state = request.app.state
    if getattr(state, "quiz_service", None) is None:
        state.quiz_service = QuizService(
            session_service(request), PgQuizStore(student_engine(request)), utcnow
        )
    return state.quiz_service  # type: ignore[no-any-return]


@router.get(
    "/api/quiz",
    tags=["quiz"],
    summary="Quiz items for the current quiz version (FR-30), cacheable for offline use",
    operation_id="getQuiz",
    response_model=QuizOut,
    responses={304: {"description": "Not modified"}},
)
async def get_quiz(request: Request, response: Response) -> Any:
    if request.headers.get("if-none-match") == _ETAG:
        return Response(status_code=304, headers=_CACHE)
    response.headers.update(_CACHE)
    return QuizOut(
        quiz_version=QUIZ_VERSION,
        items=[
            QuizItemOut(
                item_id=i.item_id,
                kind=i.kind,
                area=i.area,
                text=i.text,
                options=[{"value": c, "label": lab} for c, lab in i.options],
            )  # fmt: skip
            for i in load_content().items
        ],
    )


@router.post(
    "/api/sessions/me/quiz",
    tags=["quiz"],
    summary="Batch of quiz, tie-breaker and reality-check answers (FR-30–33, FR-02)",
    operation_id="submitQuizAnswers",
    response_model=SessionView,
    response_model_exclude_none=True,
    responses=_err(401, 403, 409, 410, 413, 422),
)
async def submit_quiz(request: Request, response: Response) -> SessionView:
    body: QuizBody = await _body(request, QuizBody)
    response.headers.update(_NO_STORE)
    batch = [AnswerIn(a.client_seq, a.item_id, a.value) for a in body.answers]
    return await quiz_service(request).submit(token_from(request), batch)
