"""Loading and validating room content (rooms/*.json) against rooms/schema.json.

This is the only module that ever reads hint text off disk. Everything downstream
(game_state.py) treats tier text as opaque strings that are released one at a time;
nothing here or elsewhere builds a prompt containing more than the single tier just
unlocked plus the puzzles' `public_description`s.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import jsonschema

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "rooms" / "schema.json"


class RoomContentError(ValueError):
    """Raised when a room JSON file is missing or fails schema validation."""


@dataclass(frozen=True)
class Tier:
    text: str
    is_solution: bool = False


@dataclass(frozen=True)
class Puzzle:
    id: str
    public_description: str
    tiers: tuple[Tier, ...]
    min_seconds_between_hints: int | None = None
    nudge_after_seconds: int | None = None
    order: int = 0


@dataclass(frozen=True)
class RoomContent:
    room_id: str
    title: str
    duration_min: int
    puzzles: tuple[Puzzle, ...]
    synopsis: str = ""
    min_seconds_between_hints: int = 45
    nudge_after_seconds: int = 180
    intro_remarks: tuple[str, ...] = field(default_factory=tuple)

    def puzzle(self, puzzle_id: str) -> Puzzle | None:
        return next((p for p in self.puzzles if p.id == puzzle_id), None)

    def public_context(self) -> list[dict[str, str]]:
        """Safe-for-LLM view of the room: puzzle ids + public descriptions only.

        Never includes tier text, synopsis beyond flavor, or anything else that
        could leak a solution. This is what gets embedded in the agent's prompt.
        """
        return [{"id": p.id, "description": p.public_description} for p in self.puzzles]


@lru_cache
def _schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _parse(data: dict) -> RoomContent:
    validator = jsonschema.Draft202012Validator(_schema())
    errors = sorted(validator.iter_errors(data), key=lambda e: e.path)
    if errors:
        messages = "; ".join(f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors)
        raise RoomContentError(f"room content failed schema validation: {messages}")

    puzzles = tuple(
        Puzzle(
            id=p["id"],
            public_description=p["public_description"],
            tiers=tuple(Tier(text=t["text"], is_solution=t.get("is_solution", False)) for t in p["tiers"]),
            min_seconds_between_hints=p.get("min_seconds_between_hints"),
            nudge_after_seconds=p.get("nudge_after_seconds"),
            order=p.get("order", 0),
        )
        for p in data["puzzles"]
    )
    puzzle_ids = [p.id for p in puzzles]
    if len(puzzle_ids) != len(set(puzzle_ids)):
        raise RoomContentError(f"duplicate puzzle ids in room '{data['room_id']}': {puzzle_ids}")

    return RoomContent(
        room_id=data["room_id"],
        title=data["title"],
        duration_min=data["duration_min"],
        puzzles=puzzles,
        synopsis=data.get("synopsis", ""),
        min_seconds_between_hints=data.get("min_seconds_between_hints", 45),
        nudge_after_seconds=data.get("nudge_after_seconds", 180),
        intro_remarks=tuple(data.get("intro_remarks", [])),
    )


def load_room(rooms_dir: Path, room_id: str) -> RoomContent:
    path = rooms_dir / f"{room_id}.json"
    if not path.exists():
        raise RoomContentError(f"no room content file at {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("room_id") != room_id:
        raise RoomContentError(
            f"room_id '{data.get('room_id')}' in {path.name} does not match requested '{room_id}'"
        )
    return _parse(data)


def list_rooms(rooms_dir: Path) -> list[str]:
    return sorted(p.stem for p in rooms_dir.glob("*.json") if p.name != "schema.json")
