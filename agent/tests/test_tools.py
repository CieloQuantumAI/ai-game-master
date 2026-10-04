"""Tool-layer tests against a mocked orchestrator HTTP API (respx) -- no LiveKit
session, no LLM, no real network. These confirm the agent-side relay never
alters, embellishes, or fabricates hint text, and that every denial reason maps
to a guidance string rather than any new factual content.
"""

from __future__ import annotations

import respx
from httpx import Response

from agent.tools import HolmesTools, OrchestratorClient

BASE = "http://orchestrator.test"


def _tools() -> HolmesTools:
    return HolmesTools(OrchestratorClient(BASE, "sess-1"))


@respx.mock
async def test_give_hint_relays_text_verbatim():
    respx.post(f"{BASE}/sessions/sess-1/puzzles/scorched_letter/hint").mock(
        return_value=Response(
            200,
            json={
                "ok": True,
                "tier": 1,
                "text": "Consider the atlas on the middle shelf.",
                "is_solution": False,
                "denial_reason": None,
                "retry_after_seconds": None,
            },
        )
    )
    result = await _tools().give_hint(None, puzzle_id="scorched_letter")
    assert result == "Consider the atlas on the middle shelf."


@respx.mock
async def test_give_hint_never_fabricates_text_on_success():
    # The tool must return exactly the API's text field, nothing appended/prepended.
    respx.post(f"{BASE}/sessions/sess-1/puzzles/p/hint").mock(
        return_value=Response(
            200,
            json={"ok": True, "tier": 2, "text": "X", "is_solution": True, "denial_reason": None, "retry_after_seconds": None},
        )
    )
    assert await _tools().give_hint(None, puzzle_id="p") == "X"


@respx.mock
async def test_rate_limited_denial_maps_to_guidance_not_fabrication():
    respx.post(f"{BASE}/sessions/sess-1/puzzles/p/hint").mock(
        return_value=Response(
            200,
            json={
                "ok": False,
                "tier": None,
                "text": None,
                "is_solution": False,
                "denial_reason": "rate_limited",
                "retry_after_seconds": 12.0,
            },
        )
    )
    result = await _tools().give_hint(None, puzzle_id="p")
    assert "too soon" in result.lower()
    assert "12" not in result  # guidance text is generic, not a leaked countdown


@respx.mock
async def test_solved_denial_guidance():
    respx.post(f"{BASE}/sessions/sess-1/puzzles/p/hint").mock(
        return_value=Response(
            200,
            json={"ok": False, "denial_reason": "solved", "text": None, "tier": None, "is_solution": False, "retry_after_seconds": None},
        )
    )
    result = await _tools().give_hint(None, puzzle_id="p")
    assert "already" in result.lower() and "solved" in result.lower()


@respx.mock
async def test_exhausted_denial_guidance():
    respx.post(f"{BASE}/sessions/sess-1/puzzles/p/hint").mock(
        return_value=Response(
            200,
            json={"ok": False, "denial_reason": "exhausted", "text": None, "tier": None, "is_solution": False, "retry_after_seconds": None},
        )
    )
    result = await _tools().give_hint(None, puzzle_id="p")
    assert "already been given" in result.lower()


@respx.mock
async def test_session_ended_denial_guidance():
    respx.post(f"{BASE}/sessions/sess-1/puzzles/p/hint").mock(
        return_value=Response(
            200,
            json={"ok": False, "denial_reason": "session_ended", "text": None, "tier": None, "is_solution": False, "retry_after_seconds": None},
        )
    )
    result = await _tools().give_hint(None, puzzle_id="p")
    assert "ended" in result.lower()


@respx.mock
async def test_time_remaining_formats_minutes_and_seconds():
    respx.get(f"{BASE}/sessions/sess-1/time_remaining").mock(
        return_value=Response(200, json={"seconds": 125})
    )
    result = await _tools().time_remaining(None)
    assert result == "2 minutes and 5 seconds remain in the game."


@respx.mock
async def test_append_transcript_line_swallows_http_errors():
    respx.post(f"{BASE}/sessions/sess-1/transcript").mock(return_value=Response(500))
    client = OrchestratorClient(BASE, "sess-1")
    await client.append_transcript_line("player", "hello")  # must not raise
