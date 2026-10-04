"""Authoritative game state and the hint ladder.

This module is pure: no network, no disk, no LiveKit. Every rule required by the
brief -- tier order, per-puzzle rate limiting, hint exhaustion, solved-locking, and
nudge gating -- lives here as plain functions over dataclasses, which is what makes
them unit-testable without an LLM and impossible for a prompt to override. The LLM
never sees this module; it only ever sees the single `text` field a successful
HintResult returns, at the moment it's returned.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from orchestrator.room_content import RoomContent


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class PuzzleState:
    puzzle_id: str
    tier_unlocked: int = 0
    last_hint_at: datetime | None = None
    solved: bool = False
    solved_at: datetime | None = None
    last_progress_at: datetime = field(default_factory=utcnow)


@dataclass
class TeamInfo:
    team_name: str
    group_size: int
    occasion: str = ""
    player_names: tuple[str, ...] = ()


@dataclass
class SessionState:
    """started_at is None from staff check-in until the wake/dispatch flow calls
    start_game() -- a team may be checked in minutes before they physically walk
    in and trigger the presence sensor, and the countdown must not run during
    that gap."""

    session_id: str
    room_id: str
    team: TeamInfo
    duration_min: int
    started_at: datetime | None = None
    muted: bool = False
    ended: bool = False
    puzzles: dict[str, PuzzleState] = field(default_factory=dict)

    def puzzle_state(self, puzzle_id: str) -> PuzzleState:
        state = self.puzzles.get(puzzle_id)
        if state is None:
            state = PuzzleState(puzzle_id=puzzle_id, last_progress_at=self.started_at or utcnow())
            self.puzzles[puzzle_id] = state
        return state


class HintDenialReason(str, Enum):
    SOLVED = "solved"
    EXHAUSTED = "exhausted"
    RATE_LIMITED = "rate_limited"
    UNKNOWN_PUZZLE = "unknown_puzzle"
    SESSION_ENDED = "session_ended"


@dataclass
class HintResult:
    ok: bool
    tier: int | None = None
    text: str | None = None
    is_solution: bool = False
    denial_reason: HintDenialReason | None = None
    retry_after_seconds: float | None = None


def time_remaining_seconds(session: SessionState, now: datetime | None = None) -> float:
    """Derived purely from started_at + duration_min - works with no network/LLM.

    Before the game has been started (started_at is None, i.e. the team has
    checked in but presence hasn't woken Holmes yet), the full duration is
    "remaining" -- the clock simply hasn't started ticking.
    """
    if session.started_at is None:
        return float(session.duration_min * 60)
    now = now or utcnow()
    elapsed = (now - session.started_at).total_seconds()
    return max(0.0, session.duration_min * 60 - elapsed)


def start_game(session: SessionState, now: datetime | None = None) -> None:
    """Called once, by the wake/dispatch flow, when presence fires (or staff
    manually starts the game). Idempotent: a second call never resets the clock."""
    if session.started_at is None:
        session.started_at = now or utcnow()


def _effective_min_seconds_between_hints(room: RoomContent, puzzle_id: str) -> int:
    puzzle = room.puzzle(puzzle_id)
    if puzzle is not None and puzzle.min_seconds_between_hints is not None:
        return puzzle.min_seconds_between_hints
    return room.min_seconds_between_hints


def _effective_nudge_after_seconds(room: RoomContent, puzzle_id: str) -> int:
    puzzle = room.puzzle(puzzle_id)
    if puzzle is not None and puzzle.nudge_after_seconds is not None:
        return puzzle.nudge_after_seconds
    return room.nudge_after_seconds


def request_hint(
    session: SessionState,
    room: RoomContent,
    puzzle_id: str,
    now: datetime | None = None,
) -> HintResult:
    """Advance one puzzle's hint ladder by exactly one tier, if allowed.

    This is the single choke point every hint passes through, whether triggered by
    a player's question (via the agent's give_hint tool), a staff "send hint now"
    button, or an automatic nudge. It never reveals more than one new tier's text.
    """
    now = now or utcnow()
    if session.ended:
        return HintResult(ok=False, denial_reason=HintDenialReason.SESSION_ENDED)

    puzzle = room.puzzle(puzzle_id)
    if puzzle is None:
        return HintResult(ok=False, denial_reason=HintDenialReason.UNKNOWN_PUZZLE)

    state = session.puzzle_state(puzzle_id)
    if state.solved:
        return HintResult(ok=False, denial_reason=HintDenialReason.SOLVED)
    if state.tier_unlocked >= len(puzzle.tiers):
        return HintResult(ok=False, denial_reason=HintDenialReason.EXHAUSTED)

    min_seconds = _effective_min_seconds_between_hints(room, puzzle_id)
    if state.last_hint_at is not None:
        elapsed = (now - state.last_hint_at).total_seconds()
        if elapsed < min_seconds:
            return HintResult(
                ok=False,
                denial_reason=HintDenialReason.RATE_LIMITED,
                retry_after_seconds=min_seconds - elapsed,
            )

    tier_content = puzzle.tiers[state.tier_unlocked]
    state.tier_unlocked += 1
    state.last_hint_at = now
    state.last_progress_at = now
    return HintResult(
        ok=True,
        tier=state.tier_unlocked,
        text=tier_content.text,
        is_solution=tier_content.is_solution,
    )


def mark_solved(session: SessionState, puzzle_id: str, now: datetime | None = None) -> None:
    """Staff/room-controller only -- the LLM has no path to call this."""
    now = now or utcnow()
    state = session.puzzle_state(puzzle_id)
    state.solved = True
    state.solved_at = now
    state.last_progress_at = now


def check_nudge(
    session: SessionState,
    room: RoomContent,
    now: datetime | None = None,
) -> tuple[str, str] | None:
    """Return (puzzle_id, text) for one puzzle due an unprompted tier-1 nudge.

    Only fires for a puzzle that has never had a hint requested (tier_unlocked == 0):
    once a team has asked for a hint, further stagnation is their call to make by
    asking again, not something the ladder advances on its own -- that would let an
    idle timer silently erode the per-puzzle rate limit. Delivering a nudge reuses
    request_hint, so it counts exactly like a player-requested tier-1 hint (starts
    the normal cooldown, same leakage guarantees, same single-tier release).
    """
    now = now or utcnow()
    if session.ended or session.started_at is None:
        return None
    for puzzle in sorted(room.puzzles, key=lambda p: p.order):
        state = session.puzzles.get(puzzle.id)
        if state is not None and (state.solved or state.tier_unlocked > 0):
            continue
        last_progress = state.last_progress_at if state is not None else session.started_at
        nudge_after = _effective_nudge_after_seconds(room, puzzle.id)
        if (now - last_progress).total_seconds() >= nudge_after:
            result = request_hint(session, room, puzzle.id, now=now)
            if result.ok and result.text is not None:
                return puzzle.id, result.text
    return None


def all_solved(session: SessionState, room: RoomContent) -> bool:
    return all(session.puzzle_state(p.id).solved for p in room.puzzles)
