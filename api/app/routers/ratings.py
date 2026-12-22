"""POST /api/sessions/me/ratings: clarity before/after and "Does this sound like you?" (1-5)."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.db.student import student_engine
from app.report.ratings import PgRatingStore, RatingKind, RatingService
from app.routers.sessions import _body, _err, token_from
from app.routers.sessions import service as session_service

router = APIRouter()


class RatingBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: RatingKind
    value: int = Field(ge=1, le=5)


def rating_service(request: Request) -> RatingService:
    state = request.app.state
    if getattr(state, "rating_service", None) is None:
        state.rating_service = RatingService(
            session_service(request), PgRatingStore(student_engine(request))
        )
    return state.rating_service  # type: ignore[no-any-return]


@router.post(
    "/api/sessions/me/ratings",
    tags=["report"],
    summary='Clarity before/after and "Does this sound like you?" (FR-11, FR-47)',
    operation_id="submitRating",
    status_code=204,
    responses={**_err(401, 403, 409, 413, 422), 204: {"description": "Saved (last value wins)"}},
)
async def submit_rating(request: Request) -> Response:
    body: RatingBody = await _body(request, RatingBody)
    await rating_service(request).save(token_from(request), body.kind, body.value)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
