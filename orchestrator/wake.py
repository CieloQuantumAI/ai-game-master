"""Wake orchestration: the one code path every trigger funnels through.

Presence (debounced), the physical button/NFC MQTT event, and the no-hardware
POST /dev/presence endpoint all call wake_pending_session() -- there is exactly
one place that starts the timer, creates the LiveKit room, dispatches the agent,
mints the kiosk token, and pushes the wake command to the kiosk.
"""

from __future__ import annotations

import logging

from orchestrator.config import Settings
from orchestrator.dispatch import create_room_and_dispatch_agent, mint_kiosk_token
from orchestrator.sessions import SessionManager
from orchestrator.ws import ConnectionHub

logger = logging.getLogger("orchestrator.wake")


async def wake_pending_session(
    settings: Settings, manager: SessionManager, hub: ConnectionHub
) -> str | None:
    """Wakes whichever session is checked in and awaiting its wake trigger.

    Returns the session_id woken, or None if nothing was pending -- a sensor
    firing with no team checked in isn't an error (staff may simply not have
    checked a team in yet), so this logs and no-ops rather than raising.
    """
    session_id = manager.pending_session_id()
    if session_id is None:
        logger.info("wake trigger fired with no pending (checked-in) session; ignoring")
        return None

    session = await manager.start_game(session_id)
    room_name = await create_room_and_dispatch_agent(settings, session_id)
    token = mint_kiosk_token(settings, session_id)

    await hub.send_to_kiosk(
        {
            "type": "wake",
            "session_id": session_id,
            "room_name": room_name,
            "livekit_url": settings.livekit_url,
            "token": token,
            "team_name": session.team.team_name,
        }
    )
    await hub.send_to_staff({"type": "session_started", "session_id": session_id})
    logger.info("woke session %s (room %s) for team %r", session_id, room_name, session.team.team_name)
    return session_id
