"""Dev-only endpoints that let the whole system run with zero hardware.

POST /dev/presence simulates the debounced mmWave sensor firing (used by
scripts/simulate_presence.py and the smoke test); POST /dev/button simulates the
physical "ask Holmes" button/NFC tap. Both call the exact same wake_pending_session
path real MQTT events would.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from orchestrator.dispatch import LiveKitNotConfigured
from orchestrator.wake import wake_pending_session

router = APIRouter(prefix="/dev", tags=["dev"])


async def _trigger_wake(request: Request) -> dict[str, str | None]:
    settings = request.app.state.settings
    manager = request.app.state.session_manager
    hub = request.app.state.hub
    try:
        session_id = await wake_pending_session(settings, manager, hub)
    except LiveKitNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"woke_session_id": session_id}


@router.post("/presence")
async def dev_presence(request: Request) -> dict[str, str | None]:
    return await _trigger_wake(request)


@router.post("/button")
async def dev_button(request: Request) -> dict[str, str | None]:
    return await _trigger_wake(request)
