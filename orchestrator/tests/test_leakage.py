"""The leakage test required by the brief: no future-tier text or solution ever
appears in anything the LLM could see -- the system-prompt-equivalent public
context, or any earlier tool output -- at any point during a full playthrough.

This never touches an LLM. It plays out a full game against the real manor.json
room content using only the orchestrator's pure functions/API surface, and
inspects exactly what would have been placed in the agent's context at each step.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from orchestrator.game_state import SessionState, TeamInfo, mark_solved, request_hint
from orchestrator.room_content import load_room
from orchestrator.tests.conftest import EPOCH

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _all_tier_texts(room) -> set[str]:
    return {tier.text for puzzle in room.puzzles for tier in puzzle.tiers}


def _unreleased_tier_texts(room, session) -> set[str]:
    released: set[str] = set()
    for puzzle in room.puzzles:
        state = session.puzzle_state(puzzle.id)
        released.update(t.text for t in puzzle.tiers[: state.tier_unlocked])
    return _all_tier_texts(room) - released


def test_public_context_contains_no_tier_text_for_any_room():
    """The system-prompt-equivalent content (public_context) must never contain
    any puzzle's hint/solution text, in any room, regardless of game progress."""
    for room_path in (REPO_ROOT / "rooms").glob("*.json"):
        if room_path.name == "schema.json":
            continue
        room = load_room(REPO_ROOT / "rooms", room_path.stem)
        public_blob = " ".join(p["description"] for p in room.public_context())
        for tier_text in _all_tier_texts(room):
            assert tier_text not in public_blob, (
                f"{room.room_id}: tier text leaked into public_context: {tier_text!r}"
            )


def test_full_playthrough_never_exposes_unreleased_tiers():
    room = load_room(REPO_ROOT / "rooms", "manor")
    session = SessionState(
        session_id="leakage-test",
        room_id=room.room_id,
        team=TeamInfo(team_name="Leak Checkers", group_size=2),
        duration_min=room.duration_min,
        started_at=EPOCH,
    )

    # Everything ever handed to "the LLM": the initial public context plus every
    # successful hint's text, accumulated across the whole game.
    llm_visible_text: list[str] = [p["description"] for p in room.public_context()]

    now = EPOCH
    for puzzle in room.puzzles:
        for _tier_index in range(len(puzzle.tiers)):
            result = request_hint(session, room, puzzle.id, now=now)
            assert result.ok, "expected tier request to succeed with cooldown respected"
            llm_visible_text.append(result.text)

            # Invariant checked after every single tool call: nothing not yet
            # unlocked appears anywhere in what's accumulated so far.
            still_hidden = _unreleased_tier_texts(room, session)
            blob = " \n ".join(llm_visible_text)
            for hidden_text in still_hidden:
                assert hidden_text not in blob, (
                    f"leaked unreleased tier for {puzzle.id!r}: {hidden_text!r}"
                )

            now += timedelta(seconds=room.min_seconds_between_hints + 1)
        mark_solved(session, puzzle.id, now=now)

    # Sanity: by the end every tier of every puzzle really was released exactly
    # once, so the invariant above was actually exercised at every tier boundary.
    assert set(llm_visible_text) >= _all_tier_texts(room)


def test_denied_hint_response_never_carries_text():
    room = load_room(REPO_ROOT / "rooms", "manor")
    session = SessionState(
        session_id="leakage-denied",
        room_id=room.room_id,
        team=TeamInfo(team_name="Leak Checkers", group_size=2),
        duration_min=room.duration_min,
        started_at=EPOCH,
    )
    puzzle = room.puzzles[0]

    # Exhaust rate limit immediately.
    request_hint(session, room, puzzle.id, now=EPOCH)
    rate_limited = request_hint(session, room, puzzle.id, now=EPOCH + timedelta(seconds=1))
    assert not rate_limited.ok
    assert rate_limited.text is None

    # Exhaust all tiers, then request once more.
    now = EPOCH
    for _ in range(len(puzzle.tiers) - 1):
        now += timedelta(seconds=room.min_seconds_between_hints + 1)
        request_hint(session, room, puzzle.id, now=now)
    now += timedelta(seconds=room.min_seconds_between_hints + 1)
    exhausted = request_hint(session, room, puzzle.id, now=now)
    assert not exhausted.ok
    assert exhausted.text is None

    mark_solved(session, puzzle.id, now=now)
    solved_denied = request_hint(session, room, puzzle.id, now=now)
    assert not solved_denied.ok
    assert solved_denied.text is None


def test_other_puzzles_content_not_exposed_by_unrelated_hint_calls():
    """Requesting a hint for one puzzle must not expose any other puzzle's tiers."""
    room = load_room(REPO_ROOT / "rooms", "manor")
    session = SessionState(
        session_id="leakage-cross-puzzle",
        room_id=room.room_id,
        team=TeamInfo(team_name="Leak Checkers", group_size=2),
        duration_min=room.duration_min,
        started_at=EPOCH,
    )
    first_puzzle = room.puzzles[0]
    other_puzzles = room.puzzles[1:]

    result = request_hint(session, room, first_puzzle.id, now=EPOCH)
    assert result.ok
    for other in other_puzzles:
        for tier in other.tiers:
            assert tier.text != result.text
            assert tier.text not in (result.text or "")
