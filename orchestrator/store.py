"""SQLite persistence for session snapshots and (optional) transcripts.

Write-through: every mutating call in sessions.py saves the whole session state
as one JSON blob immediately after. Games are human-paced (hints every tens of
seconds, not per-frame), so there's no performance reason to batch writes, and
write-through means an orchestrator crash/restart loses at most the in-flight
request -- the timer and hint ladder resume exactly where they left off, which is
what "the local game timer keeps running regardless of network state" requires in
practice (it must survive an orchestrator restart, not just a LiveKit outage).
No raw audio is ever written here; transcripts (if enabled) are text only.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from orchestrator.game_state import PuzzleState, SessionState, TeamInfo

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL,
    state_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transcript_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_transcript_session ON transcript_lines(session_id);
"""


def _default(obj: object) -> object:
    if isinstance(obj, datetime):
        return {"__dt__": obj.isoformat()}
    raise TypeError(f"not serializable: {obj!r}")


def _object_hook(d: dict) -> object:
    if "__dt__" in d:
        return datetime.fromisoformat(d["__dt__"])
    return d


def session_to_json(session: SessionState) -> str:
    return json.dumps(asdict(session), default=_default)


def session_from_json(raw: str) -> SessionState:
    data = json.loads(raw, object_hook=_object_hook)
    team_data = {**data["team"], "player_names": tuple(data["team"].get("player_names", ()))}
    team = TeamInfo(**team_data)
    puzzles = {pid: PuzzleState(**pstate) for pid, pstate in data["puzzles"].items()}
    data = {**data, "team": team, "puzzles": puzzles}
    return SessionState(**data)


class SessionStore:
    """Thin async wrapper around a single SQLite file."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    async def init(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._db_path) as db:
            await db.executescript(SCHEMA)
            await db.commit()

    async def save(self, session: SessionState) -> None:
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                INSERT INTO sessions (session_id, room_id, state_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    state_json = excluded.state_json,
                    updated_at = excluded.updated_at
                """,
                (session.session_id, session.room_id, session_to_json(session), now, now),
            )
            await db.commit()

    async def load(self, session_id: str) -> SessionState | None:
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute(
                "SELECT state_json FROM sessions WHERE session_id = ?", (session_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return session_from_json(row[0]) if row else None

    async def load_active(self) -> list[SessionState]:
        """All sessions that had not ended as of their last save -- used on startup
        to recover in-flight games after an orchestrator restart."""
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute("SELECT state_json FROM sessions") as cursor:
                rows = await cursor.fetchall()
        sessions = [session_from_json(row[0]) for row in rows]
        return [s for s in sessions if not s.ended]

    async def append_transcript_line(self, session_id: str, role: str, text: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "INSERT INTO transcript_lines (session_id, role, text, created_at) VALUES (?, ?, ?, ?)",
                (session_id, role, text, now),
            )
            await db.commit()

    async def transcript(self, session_id: str) -> list[dict[str, str]]:
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute(
                "SELECT role, text, created_at FROM transcript_lines WHERE session_id = ? ORDER BY id",
                (session_id,),
            ) as cursor:
                rows = await cursor.fetchall()
        return [{"role": r, "text": t, "created_at": c} for r, t, c in rows]

    async def purge_transcripts_older_than(self, cutoff_iso: str) -> int:
        async with aiosqlite.connect(self._db_path) as db:
            cursor = await db.execute(
                "DELETE FROM transcript_lines WHERE created_at < ?", (cutoff_iso,)
            )
            await db.commit()
            return cursor.rowcount
