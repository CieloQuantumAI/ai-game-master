"""WebSocket hub: orchestrator -> kiosk and orchestrator -> staff push channels.

One hub instance lives on app.state for the process lifetime. The kiosk socket
carries wake/sleep commands (plus, from M5 onward, forwarded agent state for the
portrait's animation) and doubles as the connectivity heartbeat the kiosk uses to
detect a dropped orchestrator and fall back to a canned line. The staff socket
carries live game status pushes so the dashboard doesn't have to poll.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("orchestrator.ws")


class ConnectionHub:
    def __init__(self) -> None:
        self._kiosk: set[WebSocket] = set()
        self._staff: set[WebSocket] = set()

    async def kiosk_connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._kiosk.add(ws)

    def kiosk_disconnect(self, ws: WebSocket) -> None:
        self._kiosk.discard(ws)

    async def staff_connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._staff.add(ws)

    def staff_disconnect(self, ws: WebSocket) -> None:
        self._staff.discard(ws)

    async def send_to_kiosk(self, message: dict[str, Any]) -> None:
        await self._broadcast(self._kiosk, message)

    async def send_to_staff(self, message: dict[str, Any]) -> None:
        await self._broadcast(self._staff, message)

    async def _broadcast(self, sockets: set[WebSocket], message: dict[str, Any]) -> None:
        dead = []
        for ws in sockets:
            try:
                await ws.send_json(message)
            except Exception:
                logger.debug("dropping dead websocket during broadcast", exc_info=True)
                dead.append(ws)
        for ws in dead:
            sockets.discard(ws)
