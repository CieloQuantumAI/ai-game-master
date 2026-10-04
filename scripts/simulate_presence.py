#!/usr/bin/env python
"""Simulate the mmWave presence sensor (or the physical button) with no hardware.

Two modes:
  --mqtt (default)  Publishes to the real presence/button MQTT topics, exactly
                     like the ESPHome firmware would -- exercises the real
                     debounce logic in orchestrator/mqtt.py end-to-end. Needs
                     Mosquitto running (`docker compose up mosquitto`).
  --direct           Skips MQTT entirely and calls POST /dev/presence directly.
                     Useful when you don't want a broker running at all.

Usage:
    uv run python scripts/simulate_presence.py                  # mqtt, presence
    uv run python scripts/simulate_presence.py --button          # mqtt, button
    uv run python scripts/simulate_presence.py --direct          # no broker needed
    uv run python scripts/simulate_presence.py --hold-seconds 5  # linger before OFF
"""

from __future__ import annotations

import argparse
import asyncio
import os

import httpx


async def simulate_via_mqtt(args: argparse.Namespace) -> None:
    import aiomqtt

    topic = args.button_topic if args.button else args.presence_topic
    payload = "ON"
    async with aiomqtt.Client(hostname=args.mqtt_host, port=args.mqtt_port) as client:
        print(f"publishing {payload!r} to {topic} on {args.mqtt_host}:{args.mqtt_port}")
        await client.publish(topic, payload=payload)
        if not args.button:
            print(f"holding presence for {args.hold_seconds}s (debounce is {args.debounce_seconds}s)...")
            await asyncio.sleep(args.hold_seconds)
            await client.publish(topic, payload="OFF")
            print("published OFF")


async def simulate_direct(args: argparse.Namespace) -> None:
    path = "/dev/button" if args.button else "/dev/presence"
    url = f"{args.orchestrator_url}{path}"
    async with httpx.AsyncClient(timeout=10.0) as client:
        print(f"POST {url}")
        resp = await client.post(url)
        resp.raise_for_status()
        print(resp.json())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--direct", action="store_true", help="call POST /dev/presence instead of using MQTT")
    parser.add_argument("--button", action="store_true", help="simulate the physical button/NFC tap instead")
    parser.add_argument("--hold-seconds", type=float, default=4.0, help="how long to hold presence ON (mqtt mode)")
    parser.add_argument(
        "--debounce-seconds", type=float, default=3.0, help="informational only, for the printed reminder"
    )
    parser.add_argument("--mqtt-host", default=os.environ.get("MQTT_HOST", "localhost"))
    parser.add_argument("--mqtt-port", type=int, default=int(os.environ.get("MQTT_PORT", "1883")))
    parser.add_argument(
        "--presence-topic", default=os.environ.get("MQTT_PRESENCE_TOPIC", "holmes/presence")
    )
    parser.add_argument("--button-topic", default=os.environ.get("MQTT_BUTTON_TOPIC", "holmes/button"))
    parser.add_argument(
        "--orchestrator-url",
        default=os.environ.get("ORCHESTRATOR_BASE_URL", "http://localhost:8000"),
    )
    args = parser.parse_args()

    if args.direct:
        asyncio.run(simulate_direct(args))
    else:
        asyncio.run(simulate_via_mqtt(args))


if __name__ == "__main__":
    main()
