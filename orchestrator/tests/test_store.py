from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from orchestrator.game_state import request_hint
from orchestrator.store import SessionStore
from orchestrator.tests.conftest import EPOCH


@pytest.fixture
async def store(tmp_path: Path) -> SessionStore:
    s = SessionStore(tmp_path / "test.sqlite3")
    await s.init()
    return s


async def test_save_and_load_round_trip(store, session, small_room):
    request_hint(session, small_room, "puzzle_a", now=EPOCH)
    await store.save(session)

    loaded = await store.load(session.session_id)
    assert loaded is not None
    assert loaded.session_id == session.session_id
    assert loaded.team.team_name == "The Testers"
    assert loaded.team.player_names == ("Ada", "Grace")
    assert loaded.puzzle_state("puzzle_a").tier_unlocked == 1
    assert loaded.puzzle_state("puzzle_a").last_hint_at == EPOCH
    assert loaded.started_at == EPOCH


async def test_load_missing_session_returns_none(store):
    assert await store.load("nope") is None


async def test_load_active_excludes_ended_sessions(store, session, small_room):
    await store.save(session)
    session.ended = True
    await store.save(session)

    active = await store.load_active()
    assert session.session_id not in [s.session_id for s in active]


async def test_load_active_includes_in_progress_sessions(store, session):
    await store.save(session)
    active = await store.load_active()
    assert [s.session_id for s in active] == [session.session_id]


async def test_transcript_append_and_read(store, session):
    await store.save(session)
    await store.append_transcript_line(session.session_id, "player", "hello Holmes")
    await store.append_transcript_line(session.session_id, "holmes", "Good evening.")

    lines = await store.transcript(session.session_id)
    assert [line["role"] for line in lines] == ["player", "holmes"]
    assert lines[0]["text"] == "hello Holmes"


async def test_purge_transcripts_older_than_cutoff(store, session):
    await store.save(session)
    await store.append_transcript_line(session.session_id, "player", "old line")
    cutoff = (EPOCH + timedelta(days=365)).isoformat()

    deleted = await store.purge_transcripts_older_than(cutoff)
    assert deleted == 1
    assert await store.transcript(session.session_id) == []
