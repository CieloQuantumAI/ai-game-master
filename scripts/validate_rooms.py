#!/usr/bin/env python
"""Validate every rooms/*.json file against rooms/schema.json.

Run via `uv run python scripts/validate_rooms.py`. Used by CI and by
docs/room-authoring.md as the thing a room owner runs after editing content.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import jsonschema

ROOMS_DIR = Path(__file__).resolve().parent.parent / "rooms"
SCHEMA_PATH = ROOMS_DIR / "schema.json"


def main() -> int:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)

    room_files = sorted(p for p in ROOMS_DIR.glob("*.json") if p.name != "schema.json")
    if not room_files:
        print(f"No room files found in {ROOMS_DIR}", file=sys.stderr)
        return 1

    failed = False
    for path in room_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        errors = sorted(validator.iter_errors(data), key=lambda e: e.path)
        if errors:
            failed = True
            print(f"INVALID: {path.name}")
            for err in errors:
                loc = "/".join(str(p) for p in err.path) or "<root>"
                print(f"  - {loc}: {err.message}")
            continue

        room_id = data["room_id"]
        if path.stem != room_id:
            failed = True
            print(f"INVALID: {path.name}: room_id '{room_id}' must match filename '{path.stem}.json'")
            continue

        puzzle_ids = [p["id"] for p in data["puzzles"]]
        if len(puzzle_ids) != len(set(puzzle_ids)):
            failed = True
            print(f"INVALID: {path.name}: duplicate puzzle ids {puzzle_ids}")
            continue

        print(f"OK: {path.name} ({len(puzzle_ids)} puzzles)")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
