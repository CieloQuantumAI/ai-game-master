"""Unit test for the transcript retention purge loop, isolated from the full
app lifespan (which runs it automatically on startup -- see test_api.py's
`client` fixture, which exercises that path implicitly on every test)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from orchestrator.app import _transcript_purge_loop
from orchestrator.store import SessionStore


async def test_purge_loop_deletes_old_lines_and_keeps_recent_ones(tmp_path: Path):
    store = SessionStore(tmp_path / "t.sqlite3")
    await store.init()

    # A line from 400 "days ago" relative to SQLite's string ordering -- we
    # don't need real wall-clock time, just something the cutoff will exclude.
    import aiosqlite

    async with aiosqlite.connect(store._db_path) as db:
        await db.execute(
            "INSERT INTO transcript_lines (session_id, role, text, created_at) VALUES (?, ?, ?, ?)",
            ("s1", "player", "ancient line", "2000-01-01T00:00:00+00:00"),
        )
        await db.commit()
    await store.append_transcript_line("s1", "player", "recent line")

    task = asyncio.create_task(_transcript_purge_loop(store, retention_days=7, interval_seconds=1000))
    await asyncio.sleep(0.05)  # let the loop's immediate first pass run
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    remaining = await store.transcript("s1")
    assert [line["text"] for line in remaining] == ["recent line"]
