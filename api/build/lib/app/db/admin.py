"""FastAPI dependency for admin routers only (C1, C7).

Used only by modules under `app/admin/` and `app/routers/admin/`. As a second lock it refuses to
hand out the pool on any path outside `/api/admin/`, so a student route that wrongly depends on
it fails closed.
"""

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from app.safety.paths import is_admin_path


def admin_engine(request: Request) -> AsyncEngine:
    if not is_admin_path(request.url.path) or request.url.path == "/api/admin":
        raise HTTPException(status_code=404, detail="NOT_FOUND")
    return request.app.state.pools.admin_engine()  # type: ignore[no-any-return]
