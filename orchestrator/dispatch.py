"""LiveKit room creation, explicit agent dispatch, and kiosk token minting.

Called by the wake flow (mqtt.py's presence handler, or POST /dev/presence) once
a checked-in session should actually begin. Each session gets a freshly-named
room (one game = one room, never reused), created with its agent dispatch
attached atomically via RoomConfiguration.agents -- so Holmes is already being
connected before the kiosk's token even reaches it, rather than a bare room with
a separate dispatch call racing the kiosk's join.
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta

from livekit import api

from orchestrator.config import Settings

logger = logging.getLogger("orchestrator.dispatch")

# How long a LiveKit room survives with nobody in it / after the last participant
# leaves, before the server tears it down on its own. Generous, since staff may
# check in a team a while before they walk in and trigger presence.
ROOM_EMPTY_TIMEOUT_SECONDS = 20 * 60
ROOM_DEPARTURE_TIMEOUT_SECONDS = 5 * 60

KIOSK_TOKEN_TTL = timedelta(hours=8)


class LiveKitNotConfigured(RuntimeError):
    """Raised when LIVEKIT_URL/LIVEKIT_API_KEY/LIVEKIT_API_SECRET aren't set."""


def _require_configured(settings: Settings) -> None:
    if not (settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret):
        raise LiveKitNotConfigured(
            "LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET must all be set "
            "(see .env.example) before a game can be dispatched to LiveKit."
        )


def room_name_for_session(session_id: str) -> str:
    return f"holmes-{session_id}"


async def create_room_and_dispatch_agent(settings: Settings, session_id: str) -> str:
    """Creates the LiveKit room for this session with the Holmes agent dispatch
    pre-attached, carrying {"session_id": ...} as job metadata. Returns the room
    name. Safe to call once per session (each session_id is a fresh UUID, so
    there's no existing-room idempotency concern to worry about)."""
    _require_configured(settings)
    room_name = room_name_for_session(session_id)
    async with api.LiveKitAPI(
        settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret
    ) as lk:
        await lk.room.create_room(
            api.CreateRoomRequest(
                name=room_name,
                empty_timeout=ROOM_EMPTY_TIMEOUT_SECONDS,
                departure_timeout=ROOM_DEPARTURE_TIMEOUT_SECONDS,
                agents=[
                    api.RoomAgentDispatch(
                        agent_name=settings.holmes_agent_name,
                        metadata=json.dumps({"session_id": session_id}),
                    )
                ],
            )
        )
    logger.info("created LiveKit room %s with agent dispatch for session %s", room_name, session_id)
    return room_name


def mint_kiosk_token(settings: Settings, session_id: str) -> str:
    """A kiosk needs to both publish (the room's microphone) and subscribe (to
    Holmes's voice) but never needs LiveKit data-channel publish -- kiosk state
    (wake/sleep/listening/etc) is pushed over the orchestrator's own WebSocket,
    not LiveKit data messages, so the room grant stays minimal."""
    _require_configured(settings)
    room_name = room_name_for_session(session_id)
    token = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(f"kiosk-{session_id}")
        .with_name("Holmes Kiosk")
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=False,
            )
        )
        .with_ttl(KIOSK_TOKEN_TTL)
    )
    return token.to_jwt()
