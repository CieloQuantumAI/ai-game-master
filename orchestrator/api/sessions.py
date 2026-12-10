"""REST API for session/game control.

Three kinds of callers hit this router:
  - The staff dashboard: check-in, live status, mute, send-hint-now, mark-solved,
    end, reset.
  - The Holmes agent's tools (agent/tools.py): give_hint, time_remaining,
    pending_nudge, public_context -- all read-only or tightly-scoped writes.
  - A room-controller API client (puzzle solved from physical sensors), which is
    just another caller of POST .../solved -- the LLM has no path to this route.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from orchestrator.api.schemas import (
    AgentStateRequest,
    CheckInRequest,
    CurrentSessionResponse,
    HintResponse,
    MuteRequest,
    NudgeResponse,
    PublicContextResponse,
    PublicPuzzle,
    SessionStatus,
    TimeRemainingResponse,
    TranscriptAppendRequest,
    TranscriptLine,
)
from orchestrator.config import Settings
from orchestrator.dispatch import LiveKitNotConfigured
from orchestrator.game_state import all_solved
from orchestrator.room_content import RoomContentError
from orchestrator.sessions import CheckInInfo, SessionManager, SessionNotFound
from orchestrator.wake import wake_pending_session
from orchestrator.ws import ConnectionHub

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _manager(request: Request) -> SessionManager:
    return request.app.state.session_manager


def _hub(request: Request) -> ConnectionHub:
    return request.app.state.hub


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("", response_model=SessionStatus)
async def check_in(body: CheckInRequest, request: Request) -> SessionStatus:
    manager = _manager(request)
    try:
        session = await manager.create_session(
            CheckInInfo(
                room_id=body.room_id,
                team_name=body.team_name,
                group_size=body.group_size,
                occasion=body.occasion,
                player_names=tuple(body.player_names),
            )
        )
    except RoomContentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    room = manager.room(session.room_id)
    return SessionStatus.build(session, room, manager.time_remaining(session.session_id))


@router.get("/current", response_model=CurrentSessionResponse)
async def get_current_session(request: Request) -> CurrentSessionResponse:
    """Lets the staff dashboard recover "what game is running" after a page
    reload -- unlike /dev/presence's pending_session_id (cleared once a game
    starts), this stays set for the session's whole lifetime. Declared before
    the /{session_id} routes below so "current" is never swallowed as a
    session_id path parameter."""
    manager = _manager(request)
    return CurrentSessionResponse(session_id=manager.current_session_id())


@router.post("/{session_id}/start", response_model=SessionStatus)
async def start_game(session_id: str, request: Request) -> SessionStatus:
    """Staff's manual override for "hardware not installed yet, or a sensor
    misfire" -- this must do the *entire* wake flow (start the timer, create
    the LiveKit room, dispatch the agent, push "wake" to the kiosk), not just
    flip the started_at flag, or the kiosk is left showing dormant forever and
    no agent ever joins the room even though the timer is quietly running.
    Delegates to the exact same wake_pending_session() that presence/button
    triggers use, so there is exactly one wake code path, not two that can
    drift apart."""
    manager = _manager(request)
    try:
        manager.get(session_id)  # 404 early if the session_id itself is bad
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc

    try:
        await wake_pending_session(_settings(request), manager, _hub(request))
    except LiveKitNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    session = manager.get(session_id)
    room = manager.room(session.room_id)
    return SessionStatus.build(session, room, manager.time_remaining(session_id))


@router.get("/{session_id}", response_model=SessionStatus)
async def get_status(session_id: str, request: Request) -> SessionStatus:
    manager = _manager(request)
    try:
        session = manager.get(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    room = manager.room(session.room_id)
    return SessionStatus.build(session, room, manager.time_remaining(session_id))


@router.get("/{session_id}/time_remaining", response_model=TimeRemainingResponse)
async def time_remaining(session_id: str, request: Request) -> TimeRemainingResponse:
    manager = _manager(request)
    try:
        return TimeRemainingResponse(seconds=manager.time_remaining(session_id))
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc


@router.get("/{session_id}/public_context", response_model=PublicContextResponse)
async def public_context(session_id: str, request: Request) -> PublicContextResponse:
    """What the agent fetches once at session start to build its prompt. Never
    includes hint text for any tier -- see RoomContent.public_context()."""
    manager = _manager(request)
    try:
        session = manager.get(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    room = manager.room(session.room_id)
    return PublicContextResponse(
        room_title=room.title,
        synopsis=room.synopsis,
        puzzles=[PublicPuzzle(id=p["id"], description=p["description"]) for p in room.public_context()],
        team_name=session.team.team_name,
        group_size=session.team.group_size,
        occasion=session.team.occasion,
        player_names=list(session.team.player_names),
    )


@router.post("/{session_id}/puzzles/{puzzle_id}/hint", response_model=HintResponse)
async def give_hint(session_id: str, puzzle_id: str, request: Request) -> HintResponse:
    """For the agent's own give_hint tool: the agent already awaits this
    response and speaks result.text itself as part of its own conversational
    turn, so this does *not* queue an announcement -- that would make Holmes
    say the same hint twice. Also nudges the kiosk's portrait with a brief
    emotion flourish -- tied to real game events (a denial vs. a fresh tier-1
    hint), not an LLM's mood, so it stays truthful to what's actually
    happening without adding any new tool the LLM could misuse."""
    manager = _manager(request)
    try:
        result = await manager.request_hint(session_id, puzzle_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc

    if result.ok and result.tier == 1:
        await _hub(request).send_to_kiosk({"type": "emotion", "emotion": "amused"})
    elif not result.ok and result.denial_reason in ("rate_limited", "exhausted"):
        await _hub(request).send_to_kiosk({"type": "emotion", "emotion": "impatient"})

    return HintResponse(**result.__dict__)


@router.post("/{session_id}/puzzles/{puzzle_id}/hint/announce", response_model=HintResponse)
async def give_hint_and_announce(session_id: str, puzzle_id: str, request: Request) -> HintResponse:
    """What the staff dashboard's "send hint now" button calls, instead of the
    plain endpoint above: identical hint-ladder logic, but also queues the
    text for the agent's announcement-poll loop to speak out loud -- unlike
    the agent's own tool call, nothing here is already about to say it."""
    manager = _manager(request)
    try:
        result = await manager.request_hint(session_id, puzzle_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc

    if result.ok and result.text is not None:
        manager.queue_announcement(session_id, puzzle_id, result.text)
        if result.tier == 1:
            await _hub(request).send_to_kiosk({"type": "emotion", "emotion": "amused"})
    elif not result.ok and result.denial_reason in ("rate_limited", "exhausted"):
        await _hub(request).send_to_kiosk({"type": "emotion", "emotion": "impatient"})

    return HintResponse(**result.__dict__)


@router.post("/{session_id}/puzzles/{puzzle_id}/solved", status_code=204)
async def mark_solved(session_id: str, puzzle_id: str, request: Request) -> None:
    manager = _manager(request)
    try:
        await manager.mark_solved(session_id, puzzle_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc

    session = manager.get(session_id)
    room = manager.room(session.room_id)
    if all_solved(session, room):
        await _hub(request).send_to_kiosk({"type": "emotion", "emotion": "triumphant"})
        await _hub(request).send_to_staff({"type": "all_solved", "session_id": session_id})


@router.post("/{session_id}/mute", status_code=204)
async def set_mute(session_id: str, body: MuteRequest, request: Request) -> None:
    manager = _manager(request)
    try:
        await manager.set_muted(session_id, body.muted)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc


@router.post("/{session_id}/end", status_code=204)
async def end_session(session_id: str, request: Request) -> None:
    manager = _manager(request)
    try:
        await manager.end_session(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    await _hub(request).send_to_kiosk({"type": "sleep", "session_id": session_id})
    await _hub(request).send_to_staff({"type": "session_ended", "session_id": session_id})


@router.post("/{session_id}/agent_state", status_code=204)
async def post_agent_state(session_id: str, body: AgentStateRequest, request: Request) -> None:
    """Relayed by the agent process from AgentSession's agent_state_changed event
    (idle/listening/thinking/speaking) -- the orchestrator doesn't interpret this,
    it's a pure pass-through to the kiosk's portrait state machine, since the
    conversation (and thus the agent's own state) lives in the agent process, not
    here. Not persisted; a missed message just means the kiosk's portrait is one
    state behind for a moment, not a correctness issue."""
    manager = _manager(request)
    try:
        manager.get(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    await _hub(request).send_to_kiosk({"type": "agent_state", "state": body.state})


@router.post("/{session_id}/reset", response_model=SessionStatus)
async def reset_session(session_id: str, request: Request) -> SessionStatus:
    manager = _manager(request)
    try:
        new_session = await manager.reset_session(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    room = manager.room(new_session.room_id)
    return SessionStatus.build(new_session, room, manager.time_remaining(new_session.session_id))


@router.get("/{session_id}/pending_nudge", response_model=NudgeResponse)
async def pending_nudge(session_id: str, request: Request) -> NudgeResponse:
    manager = _manager(request)
    try:
        nudge = await manager.check_pending_nudge(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    if nudge is None:
        return NudgeResponse()
    puzzle_id, text = nudge
    return NudgeResponse(puzzle_id=puzzle_id, text=text)


@router.get("/{session_id}/pending_announcement", response_model=NudgeResponse)
async def pending_announcement(session_id: str, request: Request) -> NudgeResponse:
    """Polled by the agent (short interval -- staff pressing a button should
    feel close to immediate) to pick up a staff/room-controller-triggered
    hint it needs to speak. At-most-once: popping clears it."""
    manager = _manager(request)
    try:
        manager.get(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    announcement = manager.pop_pending_announcement(session_id)
    if announcement is None:
        return NudgeResponse()
    puzzle_id, text = announcement
    return NudgeResponse(puzzle_id=puzzle_id, text=text)


@router.get("/{session_id}/transcript", response_model=list[TranscriptLine])
async def get_transcript(session_id: str, request: Request) -> list[TranscriptLine]:
    manager = _manager(request)
    try:
        manager.get(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    lines = await manager.transcript(session_id)
    return [TranscriptLine(**line) for line in lines]


@router.post("/{session_id}/transcript", status_code=204)
async def append_transcript_line(session_id: str, body: TranscriptAppendRequest, request: Request) -> None:
    """Pushed by the agent process (if TRANSCRIPTS_ENABLED) since the conversation
    happens there, not in the orchestrator. A no-op when transcripts are disabled."""
    manager = _manager(request)
    try:
        await manager.append_transcript_line(session_id, body.role, body.text)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
