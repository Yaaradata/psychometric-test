"""FastAPI dependency for admin routers only (C1, C7).

Used only by modules under `app/admin/` and `app/routers/admin/`. As a second lock it refuses to
hand out the pool on any path outside `/api/admin/`, so a student route that wrongly depends on
it fails closed.
"""

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncEngine


def admin_engine(request: Request) -> AsyncEngine:
    if not request.url.path.startswith("/api/admin/"):
        raise HTTPException(status_code=404, detail="NOT_FOUND")
    return request.app.state.pools.admin_engine()  # type: ignore[no-any-return]
