"""The agent's only path to game state: thin HTTP calls to the orchestrator.

Every rule (tier order, rate limits, solved-locking) is enforced server-side in
orchestrator/game_state.py. Nothing here makes a decision; it relays the
orchestrator's response and, on denial, returns an in-character framing
instruction for the LLM rather than any new factual content.
"""

from __future__ import annotations

import logging

import httpx
from livekit.agents import RunContext
from livekit.agents.llm import function_tool

logger = logging.getLogger("holmes-agent.tools")

_DENIAL_GUIDANCE = {
    "solved": (
        "This puzzle is already marked solved. If they mention it, congratulate them "
        "warmly in character; do not offer any further hints for it."
    ),
    "exhausted": (
        "Every hint for this puzzle, including the fullest one, has already been given. "
        "Encourage them to revisit what they already have rather than inventing anything new."
    ),
    "rate_limited": (
        "It is too soon to give another hint for this puzzle. Gently encourage them, in "
        "character, to keep examining it a little longer, without giving any new information."
    ),
    "unknown_puzzle": (
        "That puzzle was not recognized. Ask the players, in character, to describe or show "
        "you what they are looking at so you can tell which puzzle they mean."
    ),
    "session_ended": (
        "The game has already ended. Congratulate the team warmly and do not offer further hints."
    ),
}


class OrchestratorClient:
    """Async HTTP client bound to one session_id on the orchestrator.

    Accepts a pre-built `http` client so tests can inject one backed by an ASGI
    transport pointed directly at a real (in-process) orchestrator app, rather
    than mocking every route by hand.
    """

    def __init__(self, base_url: str, session_id: str, http: httpx.AsyncClient | None = None) -> None:
        self._session_id = session_id
        self._http = http or httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=10.0)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def fetch_public_context(self) -> dict:
        resp = await self._http.get(f"/sessions/{self._session_id}/public_context")
        resp.raise_for_status()
        return resp.json()

    async def request_hint(self, puzzle_id: str) -> dict:
        resp = await self._http.post(f"/sessions/{self._session_id}/puzzles/{puzzle_id}/hint")
        resp.raise_for_status()
        return resp.json()

    async def time_remaining_seconds(self) -> float:
        resp = await self._http.get(f"/sessions/{self._session_id}/time_remaining")
        resp.raise_for_status()
        return float(resp.json()["seconds"])

    async def pending_nudge(self) -> dict:
        resp = await self._http.get(f"/sessions/{self._session_id}/pending_nudge")
        resp.raise_for_status()
        return resp.json()

    async def pending_announcement(self) -> dict:
        """A staff/room-controller-triggered hint waiting for Holmes to speak
        it -- distinct from pending_nudge (idle-triggered) even though the
        response shape is identical, since the two have different triggers
        and the agent frames the delivery differently (see agent.py)."""
        resp = await self._http.get(f"/sessions/{self._session_id}/pending_announcement")
        resp.raise_for_status()
        return resp.json()

    async def is_muted(self) -> bool:
        resp = await self._http.get(f"/sessions/{self._session_id}")
        resp.raise_for_status()
        return bool(resp.json()["muted"])

    async def post_connectivity_alert(self, source: str, message: str) -> None:
        """Best-effort: lets the agent tell the orchestrator (which relays to
        staff) that it noticed a problem -- e.g. it's about to lose its LiveKit
        connection. If the orchestrator itself is unreachable this just fails
        silently, same as append_transcript_line; staff's own dashboard will
        separately notice it can't reach the orchestrator in that case."""
        try:
            resp = await self._http.post(
                "/connectivity_alert", json={"source": source, "message": message}
            )
            resp.raise_for_status()
        except httpx.HTTPError:
            logger.warning("failed to post connectivity alert (continuing)", exc_info=True)

    async def push_agent_state(self, state: str) -> None:
        """Best-effort relay of AgentSession's own idle/listening/thinking/speaking
        state to the kiosk (via the orchestrator's WebSocket hub) for the portrait
        state machine. A dropped message just leaves the portrait one state behind
        for a moment -- never worth failing the conversation over."""
        try:
            resp = await self._http.post(
                f"/sessions/{self._session_id}/agent_state", json={"state": state}
            )
            resp.raise_for_status()
        except httpx.HTTPError:
            logger.warning("failed to push agent state %r (continuing)", state, exc_info=True)

    async def append_transcript_line(self, role: str, text: str) -> None:
        """Best-effort: transcripts are an optional feature, never worth failing
        the conversation over, so network/HTTP errors are logged and swallowed."""
        try:
            resp = await self._http.post(
                f"/sessions/{self._session_id}/transcript",
                json={"role": role, "text": text},
            )
            resp.raise_for_status()
        except httpx.HTTPError:
            logger.warning("failed to append transcript line (continuing)", exc_info=True)


class HolmesTools:
    """Bundles the OrchestratorClient with the @function_tool methods the LLM can
    call. Instantiate once per session and pass `.all` into the Agent's tools=."""

    def __init__(self, client: OrchestratorClient) -> None:
        self._client = client

    @function_tool
    async def give_hint(self, context: RunContext, puzzle_id: str) -> str:
        """Request the next hint for a specific puzzle the players are stuck on.

        Only call this after you have already offered one brief in-character
        riddle or question of your own, per your instructions, or if the players
        explicitly insist they are stuck. Never invent hint content yourself --
        speak only what this tool returns.

        Args:
            puzzle_id: The id of the puzzle, exactly as given in your instructions
                (e.g. "scorched_letter"). Ask the players what they're looking at
                if you aren't sure which puzzle they mean.
        """
        result = await self._client.request_hint(puzzle_id)
        if not result["ok"]:
            reason = result.get("denial_reason") or "unknown_puzzle"
            return _DENIAL_GUIDANCE.get(reason, _DENIAL_GUIDANCE["unknown_puzzle"])
        return result["text"]

    @function_tool
    async def time_remaining(self, context: RunContext) -> str:
        """Report how much time remains in the current game.

        Call this when a player asks how much time is left, or something close
        to it ("how long have we got", "are we almost out of time").
        """
        seconds = await self._client.time_remaining_seconds()
        minutes, secs = divmod(int(seconds), 60)
        return f"{minutes} minutes and {secs} seconds remain in the game."

    @property
    def all(self) -> list:
        return [self.give_hint, self.time_remaining]
