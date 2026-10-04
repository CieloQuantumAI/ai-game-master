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
    CheckInRequest,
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
from orchestrator.room_content import RoomContentError
from orchestrator.sessions import CheckInInfo, SessionManager, SessionNotFound

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _manager(request: Request) -> SessionManager:
    return request.app.state.session_manager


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


@router.post("/{session_id}/start", response_model=SessionStatus)
async def start_game(session_id: str, request: Request) -> SessionStatus:
    """Called by the wake/dispatch flow once presence fires -- starts the
    countdown timer. Idempotent. Staff can also call this directly to start a
    game manually (e.g. hardware not installed yet, or a sensor misfire)."""
    manager = _manager(request)
    try:
        session = await manager.start_game(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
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
    manager = _manager(request)
    try:
        result = await manager.request_hint(session_id, puzzle_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc
    return HintResponse(**result.__dict__)


@router.post("/{session_id}/puzzles/{puzzle_id}/solved", status_code=204)
async def mark_solved(session_id: str, puzzle_id: str, request: Request) -> None:
    manager = _manager(request)
    try:
        await manager.mark_solved(session_id, puzzle_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail="session not found") from exc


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
