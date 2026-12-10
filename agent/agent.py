"""Holmes: the LiveKit voice agent entrypoint.

Run with `uv run python -m agent.agent dev` (or `lk agent dev` once an
agent-starter-style .env.local is in place) to connect to LiveKit and wait for
dispatch. All game logic lives in the orchestrator; this module's job is purely
to turn `Agent`/`AgentSession` plumbing, persona text, and per-session metadata
into a conversation, and to relay tool calls over HTTP.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    cli,
    room_io,
)
from livekit.agents.voice.events import AgentStateChangedEvent, ConversationItemAddedEvent

from agent.config import AgentSettings
from agent.providers import build_llm, build_noise_cancellation, build_stt, build_tts
from agent.tools import HolmesTools, OrchestratorClient

load_dotenv(".env.local")
load_dotenv(".env")

logger = logging.getLogger("holmes-agent")

PERSONA_PATH = Path(__file__).parent / "persona.md"


def _render_instructions(persona_text: str, public_context: dict) -> str:
    puzzle_lines = "\n".join(
        f"- {p['id']}: {p['description']}" for p in public_context["puzzles"]
    )
    player_names = ", ".join(public_context["player_names"]) or "unnamed so far"
    occasion = public_context["occasion"] or "no particular occasion mentioned"
    session_block = f"""
## Tonight's session

Room: {public_context["room_title"]}
Premise: {public_context["synopsis"]}

Puzzles in play (id: public description -- you have no hint text for these yet):
{puzzle_lines}

Team name: {public_context["team_name"]}
Group size: {public_context["group_size"]}
Occasion: {occasion}
Names you may use, if they come up naturally: {player_names}
""".strip()
    return f"{persona_text}\n\n{session_block}"


class HolmesAgent(Agent):
    def __init__(self, instructions: str, tools: HolmesTools) -> None:
        super().__init__(instructions=instructions, tools=tools.all)

    async def on_enter(self) -> None:
        self.session.generate_reply(
            instructions=(
                "Wake as if roused from a long reverie in your frame. Greet the team by "
                "name, make one small in-character observation about them from what you "
                "know so far, and invite them to begin. Keep it to three sentences or fewer."
            )
        )


async def _nudge_poll_loop(session: AgentSession, client: OrchestratorClient, interval: float) -> None:
    """Background task: periodically asks the orchestrator whether any puzzle is
    due an unprompted nudge, and if so, has Holmes offer it. The orchestrator
    decides *if*/*what* (see game_state.check_nudge); this loop only delivers it."""
    while True:
        try:
            await asyncio.sleep(interval)
            nudge = await client.pending_nudge()
            if nudge.get("puzzle_id"):
                session.generate_reply(
                    instructions=(
                        "Unprompted, in character, offer the team this nudge because they've "
                        "gone quiet on a puzzle for a while: "
                        f'"{nudge["text"]}". Keep it to three sentences or fewer and make it '
                        "feel like a spontaneous observation, not an announcement."
                    )
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("nudge poll iteration failed (continuing)", exc_info=True)


async def _announcement_poll_loop(session: AgentSession, client: OrchestratorClient, interval: float) -> None:
    """Background task: picks up a hint staff triggered via the dashboard's
    "send hint now" button (or a room-controller) and has Holmes speak it.
    Staff already saw the hint text on their own screen the moment they
    pressed the button -- this is purely about getting Holmes to say it out
    loud to the players too, which nothing else makes happen."""
    while True:
        try:
            await asyncio.sleep(interval)
            announcement = await client.pending_announcement()
            if announcement.get("puzzle_id"):
                session.generate_reply(
                    instructions=(
                        "The game master has just sent the team this hint. Deliver it now, in "
                        f'character, as your own spoken observation: "{announcement["text"]}". '
                        "Keep it to three sentences or fewer."
                    )
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("announcement poll iteration failed (continuing)", exc_info=True)


async def _mute_watch_loop(session: AgentSession, client: OrchestratorClient, interval: float) -> None:
    """Lets a human game master always take over: polls the orchestrator's
    muted flag (set by the staff dashboard's mute button) and disables both
    of Holmes's audio input and output while it's set, so he neither speaks
    nor reacts to what players say until unmuted. Re-enabling restores normal
    operation; nothing said while muted is retroactively surfaced."""
    muted = False
    while True:
        try:
            await asyncio.sleep(interval)
            now_muted = await client.is_muted()
            if now_muted != muted:
                muted = now_muted
                session.input.set_audio_enabled(not muted)
                session.output.set_audio_enabled(not muted)
                if muted:
                    await session.interrupt()
                logger.info("mute state changed: muted=%s", muted)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("mute poll iteration failed (continuing)", exc_info=True)


def build_server() -> AgentServer:
    settings = AgentSettings()
    server = AgentServer()

    @server.rtc_session(agent_name=settings.holmes_agent_name)
    async def entrypoint(ctx: JobContext) -> None:
        metadata = json.loads(ctx.job.metadata or "{}")
        session_id = metadata.get("session_id")
        if not session_id:
            raise ValueError(
                "job metadata missing 'session_id' -- the orchestrator must dispatch "
                "with {'session_id': ...} so the agent knows which game to talk to"
            )
        ctx.log_context_fields = {"room": ctx.room.name, "session_id": session_id}

        client = OrchestratorClient(settings.orchestrator_base_url, session_id)
        public_context = await client.fetch_public_context()
        instructions = _render_instructions(PERSONA_PATH.read_text(encoding="utf-8"), public_context)
        tools = HolmesTools(client)

        session: AgentSession = AgentSession(
            stt=build_stt(),
            llm=build_llm(),
            tts=build_tts(),
        )

        if settings.transcripts_enabled:

            @session.on("conversation_item_added")
            def _on_item(ev: ConversationItemAddedEvent) -> None:
                text = getattr(ev.item, "text_content", None)
                role = getattr(ev.item, "role", None)
                if text and role:
                    asyncio.create_task(client.append_transcript_line(role, text))

        @session.on("agent_state_changed")
        def _on_agent_state(ev: AgentStateChangedEvent) -> None:
            # Relayed to the kiosk's portrait state machine (see
            # docs/architecture.md). "initializing" is skipped -- the kiosk
            # treats the pre-greeting period as still "waking", not "idle".
            if ev.new_state != "initializing":
                asyncio.create_task(client.push_agent_state(ev.new_state))

        @ctx.room.on("disconnected")
        def _on_room_disconnected() -> None:
            # Best-effort -- if the whole network is down this won't land
            # either, but it covers the "LiveKit specifically dropped while
            # the local network/orchestrator is fine" case.
            asyncio.create_task(
                client.post_connectivity_alert(
                    "agent", "Lost connection to the LiveKit room unexpectedly."
                )
            )

        nudge_task = asyncio.create_task(
            _nudge_poll_loop(session, client, settings.nudge_poll_interval_seconds)
        )
        mute_task = asyncio.create_task(
            _mute_watch_loop(session, client, settings.mute_poll_interval_seconds)
        )
        announcement_task = asyncio.create_task(
            _announcement_poll_loop(session, client, settings.announcement_poll_interval_seconds)
        )

        async def _cleanup() -> None:
            nudge_task.cancel()
            mute_task.cancel()
            announcement_task.cancel()
            await client.aclose()

        ctx.add_shutdown_callback(_cleanup)

        await session.start(
            agent=HolmesAgent(instructions, tools),
            room=ctx.room,
            room_options=room_io.RoomOptions(
                audio_input=room_io.AudioInputOptions(
                    noise_cancellation=build_noise_cancellation(),
                ),
            ),
        )

    return server


server = build_server()

if __name__ == "__main__":
    cli.run_app(server)
