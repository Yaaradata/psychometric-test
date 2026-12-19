from fastapi import FastAPI

from app.config import Settings, get_settings
from app.routers import health


def create_app(settings: Settings | None = None) -> FastAPI:
    """App factory. Raises (validation error) if a required secret is missing.

    Run with: uvicorn app.main:create_app --factory
    """
    settings = settings or get_settings()
    app = FastAPI(title="AI career pathway guide API", version="0.1.0")
    app.state.settings = settings
    app.include_router(health.router)
    return app
