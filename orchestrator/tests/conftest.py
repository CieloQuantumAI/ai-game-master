from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orchestrator.app import create_app
from orchestrator.config import Settings
from orchestrator.game_state import SessionState, TeamInfo
from orchestrator.room_content import Puzzle, RoomContent, Tier

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)
REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    # Explicit empty overrides are load-bearing, not just _env_file=None:
    # agent/agent.py calls load_dotenv() at import time, and once anything in
    # the same pytest process imports it (e.g. agent/tests/test_character.py),
    # the developer's real .env.local values -- LiveKit credentials included,
    # once they're set up -- land in the real os.environ for the rest of the
    # process. pydantic-settings reads os.environ with *higher* priority than
    # any dotenv file, so _env_file=None alone doesn't stop that leak; only an
    # explicit constructor kwarg (which outranks os.environ too) reliably
    # does. Without this, "LiveKit not configured" tests pass or fail
    # depending on pytest's collection order and the developer's real
    # environment -- exactly the kind of flake that's easy to miss locally
    # and infuriating in CI.
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        livekit_url="",
        livekit_api_key="",
        livekit_api_secret="",
        orchestrator_db_path=tmp_path / "test.sqlite3",
        rooms_dir=REPO_ROOT / "rooms",
    )
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def session_id(client: TestClient) -> str:
    resp = client.post(
        "/sessions",
        json={
            "room_id": "manor",
            "team_name": "The Testers",
            "group_size": 3,
            "occasion": "birthday",
            "player_names": ["Ada", "Grace"],
        },
    )
    assert resp.status_code == 200
    return resp.json()["session_id"]


@pytest.fixture
def small_room() -> RoomContent:
    """A minimal 2-puzzle room, fast rate limits, for deterministic unit tests."""
    return RoomContent(
        room_id="testroom",
        title="Test Room",
        duration_min=30,
        min_seconds_between_hints=30,
        nudge_after_seconds=60,
        puzzles=(
            Puzzle(
                id="puzzle_a",
                public_description="A locked box with three dials.",
                tiers=(
                    Tier(text="tier1: think about the dials"),
                    Tier(text="tier2: look at the painting for numbers"),
                    Tier(text="tier3 solution: the code is 4-8-15", is_solution=True),
                ),
                order=1,
            ),
            Puzzle(
                id="puzzle_b",
                public_description="A sealed envelope.",
                tiers=(
                    Tier(text="b-tier1: hold it to the light"),
                    Tier(text="b-tier2 solution: it's blank, check the back", is_solution=True),
                ),
                min_seconds_between_hints=5,
                order=2,
            ),
        ),
    )


@pytest.fixture
def session(small_room: RoomContent) -> SessionState:
    return SessionState(
        session_id="sess-1",
        room_id=small_room.room_id,
        team=TeamInfo(team_name="The Testers", group_size=4, occasion="birthday", player_names=("Ada", "Grace")),
        duration_min=small_room.duration_min,
        started_at=EPOCH,
    )
