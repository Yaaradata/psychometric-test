"""FastAPI dependency for student routers. Never imports or returns the admin pool (C1)."""

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine


def student_engine(request: Request) -> AsyncEngine:
    return request.app.state.pools.student_engine()  # type: ignore[no-any-return]
