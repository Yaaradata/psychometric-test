from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app import versions

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"]
    release: Literal["R1", "R2"]
    kb_version: int
    rules_version: str
    prompts_version: str
    quiz_version: int


@router.get(
    "/api/health", tags=["session"], summary="Liveness and versions", operation_id="getHealth"
)
async def get_health(request: Request) -> HealthResponse:
    return HealthResponse(
        status="ok",
        release=request.app.state.settings.app_release,
        kb_version=versions.KB_VERSION,
        rules_version=versions.RULES_VERSION,
        prompts_version=versions.PROMPTS_VERSION,
        quiz_version=versions.QUIZ_VERSION,
    )
