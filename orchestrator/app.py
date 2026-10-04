"""FastAPI app factory for the orchestrator.

Run with `uv run uvicorn orchestrator.app:app --reload` or `uv run python -m orchestrator`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from orchestrator.api.alerts import router as alerts_router
from orchestrator.api.auth import router as auth_router
from orchestrator.api.config import router as config_router
from orchestrator.api.dev import router as dev_router
from orchestrator.api.rooms import router as rooms_router
from orchestrator.api.sessions import router as sessions_router
from orchestrator.config import Settings, get_settings
from orchestrator.mqtt import run_mqtt_listener
from orchestrator.sessions import SessionManager
from orchestrator.store import SessionStore
from orchestrator.ws import ConnectionHub

logger = logging.getLogger("orchestrator.app")


async def _heartbeat_loop(hub: ConnectionHub, interval_seconds: float) -> None:
    """Keeps both WebSocket channels producing traffic even when nothing
    game-related is happening, so the kiosk/staff clients' own staleness
    detection (their reconnect logic) has something to go on."""
    while True:
        await asyncio.sleep(interval_seconds)
        await hub.send_to_kiosk({"type": "ping"})
        await hub.send_to_staff({"type": "ping"})


async def _transcript_purge_loop(store: SessionStore, retention_days: int, interval_seconds: float) -> None:
    """Privacy backstop: deletes transcript lines older than the configured
    retention window, regardless of whether transcripts are currently
    enabled -- if they were ever turned on in the past, old lines should still
    age out on schedule rather than lingering because the flag got flipped
    off. No raw audio is ever written anywhere, so there's nothing else to
    purge here (see docs/privacy-notice.md)."""
    while True:
        try:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=retention_days)).isoformat()
            deleted = await store.purge_transcripts_older_than(cutoff)
            if deleted:
                logger.info("purged %d transcript line(s) older than %d day(s)", deleted, retention_days)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("transcript purge iteration failed (continuing)", exc_info=True)
        await asyncio.sleep(interval_seconds)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store = SessionStore(settings.orchestrator_db_path)
        manager = SessionManager(settings, store)
        await manager.start()
        hub = ConnectionHub()

        app.state.settings = settings
        app.state.session_manager = manager
        app.state.hub = hub

        mqtt_task: asyncio.Task[None] | None = None
        if settings.mqtt_enabled:
            mqtt_task = asyncio.create_task(run_mqtt_listener(settings, manager, hub))
        heartbeat_task = asyncio.create_task(_heartbeat_loop(hub, settings.ws_heartbeat_seconds))
        purge_task = asyncio.create_task(
            _transcript_purge_loop(
                store, settings.transcript_retention_days, settings.transcript_purge_interval_seconds
            )
        )

        try:
            yield
        finally:
            heartbeat_task.cancel()
            purge_task.cancel()
            if mqtt_task is not None:
                mqtt_task.cancel()
                try:
                    await mqtt_task
                except (asyncio.CancelledError, Exception):
                    pass

    app = FastAPI(title="Holmes Orchestrator", lifespan=lifespan)
    # The kiosk and staff SPAs are served from their own ports (and, on the
    # mini PC, the kiosk's own origin) -- all trusted local-network clients by
    # design (see docs/hardware-install.md), so a permissive CORS policy
    # matches the rest of this system's "simple, local-network trust" model
    # rather than enumerating every dev/prod origin.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(sessions_router)
    app.include_router(rooms_router)
    app.include_router(dev_router)
    app.include_router(auth_router)
    app.include_router(config_router)
    app.include_router(alerts_router)

    @app.get("/health")
    async def health() -> dict[str, object]:
        """Deliberately reports a bit more than "ok" -- see
        docs/operations.md's troubleshooting section, which uses this to tell
        "orchestrator is up but misconfigured" apart from "orchestrator is
        down" without needing to dig through logs first."""
        return {
            "status": "ok",
            "mqtt_enabled": settings.mqtt_enabled,
            "livekit_configured": bool(
                settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret
            ),
        }

    @app.websocket("/ws/kiosk")
    async def ws_kiosk(websocket: WebSocket) -> None:
        hub: ConnectionHub = websocket.app.state.hub
        await hub.kiosk_connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            hub.kiosk_disconnect(websocket)

    @app.websocket("/ws/staff")
    async def ws_staff(websocket: WebSocket) -> None:
        hub: ConnectionHub = websocket.app.state.hub
        await hub.staff_connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            hub.staff_disconnect(websocket)

    return app


app = create_app()
