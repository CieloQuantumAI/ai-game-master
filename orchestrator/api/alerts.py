"""Connectivity alerts: the kiosk or agent telling staff "something's wrong"
over the local network, independent of whichever external service (LiveKit)
actually failed. Not session-scoped -- this system serves one room, and an
alert can be relevant even outside any particular game (e.g. LiveKit down
while the kiosk sits dormant waiting for the next team).

If the orchestrator itself is unreachable, this endpoint obviously can't help
-- that case is covered by the kiosk/staff frontends independently noticing
their own connection (WebSocket/fetch) to the orchestrator has dropped.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Request

from orchestrator.api.schemas import ConnectivityAlertRequest
from orchestrator.ws import ConnectionHub

logger = logging.getLogger("orchestrator.alerts")

router = APIRouter(tags=["alerts"])


@router.post("/connectivity_alert", status_code=204)
async def post_connectivity_alert(body: ConnectivityAlertRequest, request: Request) -> None:
    hub: ConnectionHub = request.app.state.hub
    logger.warning("connectivity alert from %s: %s", body.source, body.message)
    await hub.send_to_staff({"type": "connectivity_alert", "source": body.source, "message": body.message})
