"""SessionManager: the service layer the FastAPI routes and MQTT/dispatch code call.

Ties together room content (static, loaded from disk), game state (in-memory,
mutated per-request), and the SQLite store (write-through persistence). This is
the one place that knows about all three; game_state.py itself stays pure.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from orchestrator.config import Settings
from orchestrator.game_state import (
    HintResult,
    SessionState,
    TeamInfo,
    check_nudge,
    mark_solved,
    request_hint,
    start_game,
    time_remaining_seconds,
)
from orchestrator.room_content import RoomContent, RoomContentError, load_room
from orchestrator.store import SessionStore


class SessionNotFound(KeyError):
    pass


@dataclass
class CheckInInfo:
    room_id: str
    team_name: str
    group_size: int
    occasion: str = ""
    player_names: tuple[str, ...] = ()


class SessionManager:
    def __init__(self, settings: Settings, store: SessionStore) -> None:
        self._settings = settings
        self._store = store
        self._sessions: dict[str, SessionState] = {}
        self._rooms: dict[str, RoomContent] = {}
        # Tracks whether the most recent check_nudge() call for a session already
        # delivered this exact (puzzle_id, tier) pairing, so callers that poll
        # (the agent's background nudge check) get at-most-once delivery.
        self._delivered_nudges: dict[str, tuple[str, int]] = {}
        # The most recently checked-in session still awaiting its wake trigger.
        # This system serves one physical room at a time, so "which session does
        # a presence/button event wake" is simply "whichever one is pending" --
        # there's no ambiguity to resolve since only one team is ever mid-checkin.
        self._pending_session_id: str | None = None
        # Unlike _pending_session_id (cleared once the game starts), this stays
        # set for the session's whole lifetime so the staff dashboard can
        # recover "what's the current game" after a page reload, whether it's
        # still awaiting wake or already in progress. Cleared on end_session.
        self._current_session_id: str | None = None
        # A hint unlocked by staff/a room-controller (as opposed to the agent's
        # own give_hint tool call) needs *someone* to tell the live agent to
        # actually speak it -- the agent has no idea staff just pressed a
        # button. The agent's poll loop consumes this at-most-once, same
        # pattern as nudges.
        self._pending_announcements: dict[str, tuple[str, str]] = {}

    async def start(self) -> None:
        await self._store.init()
        for session in await self._store.load_active():
            self._sessions[session.session_id] = session
            self._current_session_id = session.session_id

    def room(self, room_id: str) -> RoomContent:
        if room_id not in self._rooms:
            self._rooms[room_id] = load_room(self._settings.rooms_dir, room_id)
        return self._rooms[room_id]

    def list_room_ids(self) -> list[str]:
        from orchestrator.room_content import list_rooms

        return list_rooms(self._settings.rooms_dir)

    async def create_session(self, info: CheckInInfo) -> SessionState:
        room = self.room(info.room_id)  # raises RoomContentError if unknown/invalid
        session = SessionState(
            session_id=str(uuid.uuid4()),
            room_id=info.room_id,
            team=TeamInfo(
                team_name=info.team_name,
                group_size=info.group_size,
                occasion=info.occasion,
                player_names=info.player_names,
            ),
            duration_min=room.duration_min,
        )
        self._sessions[session.session_id] = session
        self._pending_session_id = session.session_id
        self._current_session_id = session.session_id
        await self._store.save(session)
        return session

    def pending_session_id(self) -> str | None:
        return self._pending_session_id

    def current_session_id(self) -> str | None:
        return self._current_session_id

    async def start_game(self, session_id: str) -> SessionState:
        """Called by the wake/dispatch flow once presence fires (or staff starts
        the game manually). Idempotent -- a repeat call never resets the clock."""
        session = self.get(session_id)
        start_game(session)
        if self._pending_session_id == session_id:
            self._pending_session_id = None
        await self._save(session)
        return session

    def get(self, session_id: str) -> SessionState:
        session = self._sessions.get(session_id)
        if session is None:
            raise SessionNotFound(session_id)
        return session

    async def _save(self, session: SessionState) -> None:
        await self._store.save(session)

    async def request_hint(self, session_id: str, puzzle_id: str) -> HintResult:
        session = self.get(session_id)
        room = self.room(session.room_id)
        result = request_hint(session, room, puzzle_id)
        await self._save(session)
        return result

    async def mark_solved(self, session_id: str, puzzle_id: str) -> None:
        session = self.get(session_id)
        mark_solved(session, puzzle_id)
        await self._save(session)

    async def set_muted(self, session_id: str, muted: bool) -> None:
        session = self.get(session_id)
        session.muted = muted
        await self._save(session)

    async def end_session(self, session_id: str) -> None:
        session = self.get(session_id)
        session.ended = True
        if self._current_session_id == session_id:
            self._current_session_id = None
        await self._save(session)

    async def reset_session(self, session_id: str) -> SessionState:
        """Re-create a fresh SessionState for the same room/team, new id, timer
        restarted. Used by the staff dashboard's "reset room" button."""
        old = self.get(session_id)
        old.ended = True
        await self._save(old)
        return await self.create_session(
            CheckInInfo(
                room_id=old.room_id,
                team_name=old.team.team_name,
                group_size=old.team.group_size,
                occasion=old.team.occasion,
                player_names=old.team.player_names,
            )
        )

    def time_remaining(self, session_id: str) -> float:
        return time_remaining_seconds(self.get(session_id))

    async def check_pending_nudge(self, session_id: str) -> tuple[str, str] | None:
        """At-most-once delivery: the same nudge is only ever returned once, even
        if the agent's polling loop calls this again before the next tier change."""
        session = self.get(session_id)
        room = self.room(session.room_id)
        nudge = check_nudge(session, room)
        if nudge is None:
            return None
        puzzle_id, text = nudge
        key = f"{session_id}:{puzzle_id}"
        tier = session.puzzle_state(puzzle_id).tier_unlocked
        if self._delivered_nudges.get(key) == (puzzle_id, tier):
            return None
        self._delivered_nudges[key] = (puzzle_id, tier)
        await self._save(session)
        return nudge

    def queue_announcement(self, session_id: str, puzzle_id: str, text: str) -> None:
        """Called after a staff/room-controller-triggered hint succeeds -- the
        agent's announcement-poll loop picks this up and has Holmes speak it.
        Overwrites any not-yet-delivered announcement for this session; in
        practice staff presses one button at a time, and losing an
        extremely-rapid second press in favor of a fresh one is harmless."""
        self._pending_announcements[session_id] = (puzzle_id, text)

    def pop_pending_announcement(self, session_id: str) -> tuple[str, str] | None:
        return self._pending_announcements.pop(session_id, None)

    async def append_transcript_line(self, session_id: str, role: str, text: str) -> None:
        self.get(session_id)  # raises SessionNotFound for an unknown/typo'd session_id
        if not self._settings.transcripts_enabled:
            return
        await self._store.append_transcript_line(session_id, role, text)

    async def transcript(self, session_id: str) -> list[dict[str, str]]:
        return await self._store.transcript(session_id)


__all__ = ["SessionManager", "CheckInInfo", "SessionNotFound", "RoomContentError"]
