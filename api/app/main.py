from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.admin import routes as admin_routes
from app.config import Settings, get_settings
from app.db.pools import Pools
from app.routers import health, sessions
from app.safety import errors
from app.safety.http import RequestSafetyMiddleware
from app.safety.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    """App factory. Raises (validation error) if a required secret is missing.

    Run with: uvicorn app.main:create_app --factory --no-access-log
    """
    settings = settings or get_settings()
    configure_logging()
    pools = Pools(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await pools.dispose()

    app = FastAPI(title="AI career pathway guide API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.pools = pools
    errors.install(app)
    app.add_middleware(RequestSafetyMiddleware, settings=settings)
    app.include_router(health.router)
    app.include_router(sessions.router)
    app.include_router(admin_routes.router)
    return app
