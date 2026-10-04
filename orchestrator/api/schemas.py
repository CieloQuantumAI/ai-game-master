"""Pydantic request/response models for the orchestrator REST API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from orchestrator.game_state import HintDenialReason, SessionState
from orchestrator.room_content import RoomContent

AgentState = Literal["idle", "listening", "thinking", "speaking"]


class AgentStateRequest(BaseModel):
    state: AgentState


class CurrentSessionResponse(BaseModel):
    session_id: str | None = None


class PublicConfigResponse(BaseModel):
    transcripts_enabled: bool


class StaffVerifyRequest(BaseModel):
    passcode: str


class ConnectivityAlertRequest(BaseModel):
    source: Literal["kiosk", "agent"]
    message: str


class CheckInRequest(BaseModel):
    room_id: str
    team_name: str
    group_size: int = Field(ge=1, le=20)
    occasion: str = ""
    player_names: list[str] = Field(default_factory=list)


class PuzzleStatus(BaseModel):
    id: str
    public_description: str
    tiers_total: int
    tier_unlocked: int
    solved: bool


class SessionStatus(BaseModel):
    session_id: str
    room_id: str
    room_title: str
    team_name: str
    group_size: int
    occasion: str
    player_names: list[str]
    duration_min: int
    time_remaining_seconds: float
    started: bool
    muted: bool
    ended: bool
    puzzles: list[PuzzleStatus]

    @classmethod
    def build(cls, session: SessionState, room: RoomContent, seconds_left: float) -> SessionStatus:
        return cls(
            session_id=session.session_id,
            room_id=session.room_id,
            room_title=room.title,
            team_name=session.team.team_name,
            group_size=session.team.group_size,
            occasion=session.team.occasion,
            player_names=list(session.team.player_names),
            duration_min=session.duration_min,
            time_remaining_seconds=seconds_left,
            started=session.started_at is not None,
            muted=session.muted,
            ended=session.ended,
            puzzles=[
                PuzzleStatus(
                    id=p.id,
                    public_description=p.public_description,
                    tiers_total=len(p.tiers),
                    tier_unlocked=session.puzzle_state(p.id).tier_unlocked,
                    solved=session.puzzle_state(p.id).solved,
                )
                for p in room.puzzles
            ],
        )


class HintResponse(BaseModel):
    ok: bool
    tier: int | None = None
    text: str | None = None
    is_solution: bool = False
    denial_reason: HintDenialReason | None = None
    retry_after_seconds: float | None = None


class MuteRequest(BaseModel):
    muted: bool


class TimeRemainingResponse(BaseModel):
    seconds: float


class NudgeResponse(BaseModel):
    puzzle_id: str | None = None
    text: str | None = None


class PublicPuzzle(BaseModel):
    id: str
    description: str


class PublicContextResponse(BaseModel):
    room_title: str
    synopsis: str
    puzzles: list[PublicPuzzle]
    team_name: str
    group_size: int
    occasion: str
    player_names: list[str]


class TranscriptLine(BaseModel):
    role: str
    text: str
    created_at: str


class TranscriptAppendRequest(BaseModel):
    role: str
    text: str
