"""MQTT listener: presence (debounced) and the physical button/NFC trigger.

Both event sources funnel into the same wake_pending_session() call. Runs as a
long-lived background task (see app.py's lifespan); reconnects with a short
backoff if the broker connection drops, since Mosquitto restarting shouldn't
require restarting the orchestrator.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import aiomqtt

from orchestrator.config import Settings
from orchestrator.sessions import SessionManager
from orchestrator.wake import wake_pending_session
from orchestrator.ws import ConnectionHub

logger = logging.getLogger("orchestrator.mqtt")

_PRESENT_PAYLOADS = {"on", "1", "true"}
_RECONNECT_DELAY_SECONDS = 5.0


class PresenceDebouncer:
    """Requires continuous presence for `debounce_seconds` before confirming.

    A single ON->OFF->ON flicker within the window cancels and restarts the
    timer rather than confirming -- this is what "require ~3s continuous
    presence" means in practice, since mmWave sensors can flicker briefly.
    """

    def __init__(self, debounce_seconds: float, on_confirmed: Callable[[], Awaitable[None]]) -> None:
        self._debounce_seconds = debounce_seconds
        self._on_confirmed = on_confirmed
        self._task: asyncio.Task[None] | None = None

    def handle(self, present: bool) -> None:
        if present:
            if self._task is None or self._task.done():
                self._task = asyncio.create_task(self._confirm_after_delay())
        else:
            if self._task is not None:
                self._task.cancel()
                self._task = None

    async def _confirm_after_delay(self) -> None:
        await asyncio.sleep(self._debounce_seconds)
        await self._on_confirmed()

    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None


async def run_mqtt_listener(settings: Settings, manager: SessionManager, hub: ConnectionHub) -> None:
    async def confirmed_presence() -> None:
        await wake_pending_session(settings, manager, hub)

    debouncer = PresenceDebouncer(settings.presence_debounce_seconds, confirmed_presence)

    try:
        while True:
            try:
                async with aiomqtt.Client(
                    hostname=settings.mqtt_host,
                    port=settings.mqtt_port,
                    username=settings.mqtt_username or None,
                    password=settings.mqtt_password or None,
                ) as client:
                    await client.subscribe(settings.mqtt_presence_topic)
                    await client.subscribe(settings.mqtt_button_topic)
                    logger.info(
                        "MQTT listener connected to %s:%s (topics: %s, %s)",
                        settings.mqtt_host,
                        settings.mqtt_port,
                        settings.mqtt_presence_topic,
                        settings.mqtt_button_topic,
                    )
                    async for message in client.messages:
                        topic = str(message.topic)
                        payload = (
                            message.payload.decode("utf-8", errors="ignore").strip().lower()
                            if isinstance(message.payload, bytes | bytearray)
                            else str(message.payload).strip().lower()
                        )
                        if topic == settings.mqtt_presence_topic:
                            debouncer.handle(payload in _PRESENT_PAYLOADS)
                        elif topic == settings.mqtt_button_topic:
                            logger.info("physical button/NFC trigger received")
                            await wake_pending_session(settings, manager, hub)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning(
                    "MQTT listener error, reconnecting in %.0fs", _RECONNECT_DELAY_SECONDS, exc_info=True
                )
                await asyncio.sleep(_RECONNECT_DELAY_SECONDS)
    finally:
        debouncer.cancel()
