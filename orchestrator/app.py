"""FastAPI app factory for the orchestrator.

Run with `uv run uvicorn orchestrator.app:app --reload` or `uv run python -m orchestrator`.
MQTT listening, presence debouncing, and LiveKit dispatch are wired in M4
(orchestrator/mqtt.py, orchestrator/dispatch.py) and attached here via the same
lifespan context.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from orchestrator.api.rooms import router as rooms_router
from orchestrator.api.sessions import router as sessions_router
from orchestrator.config import Settings, get_settings
from orchestrator.sessions import SessionManager
from orchestrator.store import SessionStore


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store = SessionStore(settings.orchestrator_db_path)
        manager = SessionManager(settings, store)
        await manager.start()
        app.state.settings = settings
        app.state.session_manager = manager
        yield

    app = FastAPI(title="Holmes Orchestrator", lifespan=lifespan)
    app.include_router(sessions_router)
    app.include_router(rooms_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
