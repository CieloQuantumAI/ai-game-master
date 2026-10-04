"""Unit tests for PresenceDebouncer -- the "require ~3s continuous presence"
logic -- in isolation from any real MQTT broker. The full MQTT wiring
(run_mqtt_listener) is exercised against a real Mosquitto by
scripts/smoke_test.py, not here.
"""

from __future__ import annotations

import asyncio

from orchestrator.mqtt import PresenceDebouncer

DEBOUNCE = 0.05  # seconds, fast for tests


async def test_confirms_after_continuous_presence():
    confirmed = asyncio.Event()

    async def on_confirmed() -> None:
        confirmed.set()

    debouncer = PresenceDebouncer(DEBOUNCE, on_confirmed)
    debouncer.handle(True)
    assert not confirmed.is_set()  # not yet -- debounce window hasn't elapsed

    await asyncio.sleep(DEBOUNCE * 2)
    assert confirmed.is_set()


async def test_presence_lost_before_debounce_cancels_confirmation():
    confirmed = asyncio.Event()

    async def on_confirmed() -> None:
        confirmed.set()

    debouncer = PresenceDebouncer(DEBOUNCE, on_confirmed)
    debouncer.handle(True)
    debouncer.handle(False)  # left before the debounce window elapsed

    await asyncio.sleep(DEBOUNCE * 2)
    assert not confirmed.is_set()


async def test_flicker_restarts_the_window_rather_than_confirming_early():
    confirm_count = 0

    async def on_confirmed() -> None:
        nonlocal confirm_count
        confirm_count += 1

    debouncer = PresenceDebouncer(DEBOUNCE, on_confirmed)
    debouncer.handle(True)
    await asyncio.sleep(DEBOUNCE * 0.5)
    debouncer.handle(False)  # flicker off
    debouncer.handle(True)  # back on -- window must restart, not resume
    await asyncio.sleep(DEBOUNCE * 0.5)
    assert confirm_count == 0  # original window would have elapsed by now

    await asyncio.sleep(DEBOUNCE)
    assert confirm_count == 1


async def test_multiple_on_signals_confirm_only_once():
    confirm_count = 0

    async def on_confirmed() -> None:
        nonlocal confirm_count
        confirm_count += 1

    debouncer = PresenceDebouncer(DEBOUNCE, on_confirmed)
    debouncer.handle(True)
    debouncer.handle(True)  # e.g. repeated ON messages from the sensor
    debouncer.handle(True)

    await asyncio.sleep(DEBOUNCE * 2)
    assert confirm_count == 1


async def test_cancel_stops_pending_confirmation():
    confirmed = asyncio.Event()

    async def on_confirmed() -> None:
        confirmed.set()

    debouncer = PresenceDebouncer(DEBOUNCE, on_confirmed)
    debouncer.handle(True)
    debouncer.cancel()

    await asyncio.sleep(DEBOUNCE * 2)
    assert not confirmed.is_set()
