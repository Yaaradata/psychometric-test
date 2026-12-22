from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.admin import ops_routes as admin_ops_routes
from app.admin import routes as admin_routes
from app.ai import wiring as ai_wiring
from app.config import Settings, get_settings
from app.db.pools import Pools
from app.routers import chat, health, quiz, ratings, report, sessions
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
    async def lifespan(a: FastAPI) -> AsyncIterator[None]:
        yield
        await ai_wiring.aclose(a.state)
        await pools.dispose()

    app = FastAPI(title="AI career pathway guide API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.pools = pools
    # Loads and hashes the prompts once; a missing prompt stops startup (ai-call-design §8).
    ai_wiring.install(app, settings)
    errors.install(app)
    app.add_middleware(RequestSafetyMiddleware, settings=settings)
    app.include_router(health.router)
    app.include_router(sessions.router)
    app.include_router(admin_routes.router)
    app.include_router(admin_ops_routes.router)
    app.include_router(ratings.router)
    app.include_router(quiz.router)
    app.include_router(chat.router)
    app.include_router(report.router)
    return app
