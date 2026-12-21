from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.config import Settings


class Pools:
    """Holds the two engines. Engines are built on first use so startup needs no database."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._student: AsyncEngine | None = None
        self._admin: AsyncEngine | None = None

    def student_engine(self) -> AsyncEngine:
        if self._student is None:
            url = self._settings.database_url_student.get_secret_value()
            self._student = create_async_engine(url, pool_size=10, pool_pre_ping=True)
        return self._student

    def admin_engine(self) -> AsyncEngine:
        if self._admin is None:
            url = self._settings.database_url_admin.get_secret_value()
            self._admin = create_async_engine(url, pool_size=3, pool_pre_ping=True)
        return self._admin

    async def dispose(self) -> None:
        for engine in (self._student, self._admin):
            if engine is not None:
                await engine.dispose()
