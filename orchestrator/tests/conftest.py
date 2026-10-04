from __future__ import annotations

from datetime import datetime, timezone

import pytest

from orchestrator.game_state import SessionState, TeamInfo
from orchestrator.room_content import Puzzle, RoomContent, Tier

EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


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
