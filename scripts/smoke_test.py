#!/usr/bin/env python
"""End-to-end smoke test: boots the orchestrator, simulates presence, and runs
a full scripted game through the same REST API the staff dashboard and
Holmes's own tools use -- check-in, wake, hint ladder, solving every puzzle,
ending the game -- then tears everything down.

Always exercises the orchestrator-only game flow, which needs zero hardware
and zero API keys. If LIVEKIT_URL/LIVEKIT_API_KEY/LIVEKIT_API_SECRET are set
(in the environment or .env.local), it additionally verifies presence
actually creates a LiveKit room and dispatches the agent; otherwise it
confirms that path fails the way it's supposed to (a clean 503, not a crash)
and starts the game manually to keep testing everything else. It also opens a
real WebSocket to /ws/kiosk to verify the wire protocol the kiosk frontend
depends on, without needing Node/the kiosk dev server running.

Usage: uv run python scripts/smoke_test.py
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
ORCH_HOST = "127.0.0.1"
ORCH_PORT = 8999
ORCH_BASE = f"http://{ORCH_HOST}:{ORCH_PORT}"
STARTUP_TIMEOUT_S = 20.0
KIOSK_WS_WAIT_S = 6.0


def _step(msg: str) -> None:
    print(f"\n=== {msg} ===")


async def _wait_for_health(client: httpx.AsyncClient) -> dict:
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            resp = await client.get(f"{ORCH_BASE}/health")
            if resp.status_code == 200:
                return resp.json()
        except httpx.HTTPError as exc:
            last_error = exc
        await asyncio.sleep(0.3)
    raise RuntimeError(f"orchestrator did not become healthy in time: {last_error}")


async def _check_in(client: httpx.AsyncClient) -> dict:
    resp = await client.post(
        f"{ORCH_BASE}/sessions",
        json={
            "room_id": "manor",
            "team_name": "Smoke Test Squad",
            "group_size": 3,
            "occasion": "smoke test",
            "player_names": ["Ada", "Grace", "Hedy"],
        },
    )
    resp.raise_for_status()
    session = resp.json()
    assert session["started"] is False, session
    print(f"checked in session {session['session_id']} ({len(session['puzzles'])} puzzles)")
    return session


async def _trigger_wake_and_verify(
    client: httpx.AsyncClient, session_id: str, livekit_configured: bool
) -> None:
    async with websockets.connect(f"ws://{ORCH_HOST}:{ORCH_PORT}/ws/kiosk") as kiosk_ws:
        resp = await client.post(f"{ORCH_BASE}/dev/presence")

        if livekit_configured:
            resp.raise_for_status()
            assert resp.json()["woke_session_id"] == session_id, resp.json()
            raw = await asyncio.wait_for(kiosk_ws.recv(), timeout=KIOSK_WS_WAIT_S)
            message = json.loads(raw)
            assert message["type"] == "wake", message
            assert message["session_id"] == session_id, message
            print("LiveKit configured: presence woke the session and the kiosk received 'wake' over WS")
        else:
            assert resp.status_code == 503, resp.text
            print(
                "LiveKit not configured in this environment -- /dev/presence correctly "
                "returned 503 rather than crashing (see docs/handoff-checklist.md). "
                "Starting the game manually via POST /start to continue the smoke test."
            )
            resp = await client.post(f"{ORCH_BASE}/sessions/{session_id}/start")
            resp.raise_for_status()
            # Still confirm the kiosk WS channel itself is alive via the heartbeat.
            raw = await asyncio.wait_for(kiosk_ws.recv(), timeout=KIOSK_WS_WAIT_S + 5.0)
            assert json.loads(raw)["type"] == "ping", raw
            print("kiosk WebSocket heartbeat received -- WS infra is healthy")


async def _verify_no_leakage(client: httpx.AsyncClient, session_id: str, manor: dict) -> None:
    all_tier_text = {t["text"] for p in manor["puzzles"] for t in p["tiers"]}
    public_context = (await client.get(f"{ORCH_BASE}/sessions/{session_id}/public_context")).json()
    blob = json.dumps(public_context)
    leaked = [t for t in all_tier_text if t in blob]
    assert not leaked, f"leaked hint text in public_context: {leaked}"
    print("no hint/solution text present in public_context")


async def _run_hint_ladder_and_solve(client: httpx.AsyncClient, session_id: str, manor: dict) -> None:
    for puzzle in manor["puzzles"]:
        puzzle_id = puzzle["id"]
        resp = await client.post(f"{ORCH_BASE}/sessions/{session_id}/puzzles/{puzzle_id}/hint")
        resp.raise_for_status()
        hint = resp.json()
        assert hint["ok"] is True and hint["tier"] == 1, hint
        print(f"{puzzle_id}: tier 1 hint delivered ({hint['text'][:60]}...)")

        # Rate limit should block an immediate second request for this puzzle.
        denied = (await client.post(f"{ORCH_BASE}/sessions/{session_id}/puzzles/{puzzle_id}/hint")).json()
        assert denied["ok"] is False and denied["denial_reason"] == "rate_limited", denied

    for puzzle in manor["puzzles"]:
        resp = await client.post(f"{ORCH_BASE}/sessions/{session_id}/puzzles/{puzzle['id']}/solved")
        resp.raise_for_status()

    status = (await client.get(f"{ORCH_BASE}/sessions/{session_id}")).json()
    assert all(p["solved"] for p in status["puzzles"]), status
    print("all puzzles solved")


async def _end_game(client: httpx.AsyncClient, session_id: str) -> None:
    resp = await client.post(f"{ORCH_BASE}/sessions/{session_id}/end")
    resp.raise_for_status()
    status = (await client.get(f"{ORCH_BASE}/sessions/{session_id}")).json()
    assert status["ended"] is True, status
    print("game ended cleanly")


async def run_scripted_game() -> None:
    manor = json.loads((REPO_ROOT / "rooms" / "manor.json").read_text(encoding="utf-8"))

    async with httpx.AsyncClient(timeout=10.0) as client:
        _step("Waiting for orchestrator health")
        health = await _wait_for_health(client)
        print(f"orchestrator healthy: {health}")

        _step("Checking in a team")
        session = await _check_in(client)
        session_id = session["session_id"]

        _step("Triggering presence and verifying the kiosk WebSocket contract")
        await _trigger_wake_and_verify(client, session_id, health["livekit_configured"])

        _step("Leakage check")
        await _verify_no_leakage(client, session_id, manor)

        _step("Running the hint ladder and solving every puzzle")
        await _run_hint_ladder_and_solve(client, session_id, manor)

        _step("Ending the game")
        await _end_game(client, session_id)


def main() -> int:
    load_dotenv(REPO_ROOT / ".env.local")
    load_dotenv(REPO_ROOT / ".env")

    _step("Starting orchestrator")
    with tempfile.TemporaryDirectory() as tmp:
        env = {
            **os.environ,
            "ORCHESTRATOR_DB_PATH": str(Path(tmp) / "smoke.sqlite3"),
            "MQTT_ENABLED": "false",
            "WS_HEARTBEAT_SECONDS": "3",
        }
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "orchestrator.app:app",
                "--host",
                ORCH_HOST,
                "--port",
                str(ORCH_PORT),
            ],
            cwd=REPO_ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            asyncio.run(run_scripted_game())
        except BaseException:
            print("\n--- orchestrator output ---")
            if proc.stdout:
                print(proc.stdout.read())
            raise
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    print("\nSMOKE TEST PASSED")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print(f"\nSMOKE TEST FAILED: {exc}")
        sys.exit(1)
    except Exception as exc:
        print(f"\nSMOKE TEST ERROR: {exc!r}")
        sys.exit(1)
