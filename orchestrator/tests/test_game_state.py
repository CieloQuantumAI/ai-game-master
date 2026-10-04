from __future__ import annotations

from datetime import timedelta

from orchestrator.game_state import (
    HintDenialReason,
    check_nudge,
    mark_solved,
    request_hint,
    start_game,
    time_remaining_seconds,
)
from orchestrator.tests.conftest import EPOCH


def test_first_hint_returns_tier_1(session, small_room):
    result = request_hint(session, small_room, "puzzle_a", now=EPOCH)
    assert result.ok
    assert result.tier == 1
    assert result.text == "tier1: think about the dials"
    assert result.is_solution is False


def test_tiers_are_released_in_order(session, small_room):
    first = request_hint(session, small_room, "puzzle_a", now=EPOCH)
    second = request_hint(
        session, small_room, "puzzle_a", now=EPOCH + timedelta(seconds=31)
    )
    third = request_hint(
        session, small_room, "puzzle_a", now=EPOCH + timedelta(seconds=62)
    )
    assert [first.tier, second.tier, third.tier] == [1, 2, 3]
    assert [first.text, second.text, third.text] == [
        "tier1: think about the dials",
        "tier2: look at the painting for numbers",
        "tier3 solution: the code is 4-8-15",
    ]
    assert third.is_solution is True


def test_second_hint_never_leaks_future_tier_text(session, small_room):
    # Regression guard: a successful hint result must contain ONLY the tier it
    # unlocked, never the full ladder or any later tier's text.
    result = request_hint(session, small_room, "puzzle_a", now=EPOCH)
    assert "painting" not in result.text
    assert "4-8-15" not in result.text


def test_rate_limit_blocks_immediate_second_request(session, small_room):
    request_hint(session, small_room, "puzzle_a", now=EPOCH)
    denied = request_hint(session, small_room, "puzzle_a", now=EPOCH + timedelta(seconds=5))
    assert not denied.ok
    assert denied.denial_reason == HintDenialReason.RATE_LIMITED
    assert denied.retry_after_seconds == 25
    assert denied.text is None


def test_rate_limit_is_per_puzzle(session, small_room):
    # puzzle_b has a 5s cooldown override, independent of puzzle_a's 30s.
    request_hint(session, small_room, "puzzle_a", now=EPOCH)
    b_result = request_hint(session, small_room, "puzzle_b", now=EPOCH + timedelta(seconds=1))
    assert b_result.ok
    assert b_result.tier == 1


def test_hints_exhausted_after_final_tier(session, small_room):
    request_hint(session, small_room, "puzzle_b", now=EPOCH)
    request_hint(session, small_room, "puzzle_b", now=EPOCH + timedelta(seconds=10))
    denied = request_hint(session, small_room, "puzzle_b", now=EPOCH + timedelta(seconds=20))
    assert not denied.ok
    assert denied.denial_reason == HintDenialReason.EXHAUSTED
    assert denied.text is None


def test_solved_puzzle_refuses_further_hints(session, small_room):
    mark_solved(session, "puzzle_a", now=EPOCH)
    denied = request_hint(session, small_room, "puzzle_a", now=EPOCH + timedelta(seconds=1))
    assert not denied.ok
    assert denied.denial_reason == HintDenialReason.SOLVED
    assert denied.text is None


def test_unknown_puzzle_is_rejected(session, small_room):
    denied = request_hint(session, small_room, "does_not_exist", now=EPOCH)
    assert not denied.ok
    assert denied.denial_reason == HintDenialReason.UNKNOWN_PUZZLE


def test_ended_session_refuses_hints(session, small_room):
    session.ended = True
    denied = request_hint(session, small_room, "puzzle_a", now=EPOCH)
    assert not denied.ok
    assert denied.denial_reason == HintDenialReason.SESSION_ENDED


def test_mark_solved_is_staff_only_path_not_reachable_via_hints(session, small_room):
    # There is no sequence of request_hint calls that sets `solved`; only
    # mark_solved does. This documents that invariant directly.
    for _ in range(10):
        request_hint(session, small_room, "puzzle_a", now=EPOCH)
    assert session.puzzle_state("puzzle_a").solved is False


def test_time_remaining_counts_down_and_floors_at_zero(session, small_room):
    assert time_remaining_seconds(session, now=EPOCH) == 30 * 60
    assert time_remaining_seconds(session, now=EPOCH + timedelta(minutes=10)) == 20 * 60
    assert time_remaining_seconds(session, now=EPOCH + timedelta(hours=5)) == 0


def test_time_remaining_does_not_depend_on_mute_or_network_state(session, small_room):
    # The timer is a pure function of started_at + duration_min; muting or any
    # "network down" flag elsewhere in the system cannot pause or skew it.
    session.muted = True
    assert time_remaining_seconds(session, now=EPOCH + timedelta(minutes=1)) == 29 * 60


def test_nudge_fires_after_idle_threshold_with_no_prior_hint(session, small_room):
    assert check_nudge(session, small_room, now=EPOCH + timedelta(seconds=59)) is None
    nudge = check_nudge(session, small_room, now=EPOCH + timedelta(seconds=61))
    assert nudge == ("puzzle_a", "tier1: think about the dials")


def test_nudge_counts_as_tier_1_and_starts_rate_limit(session, small_room):
    check_nudge(session, small_room, now=EPOCH + timedelta(seconds=61))
    state = session.puzzle_state("puzzle_a")
    assert state.tier_unlocked == 1
    assert state.last_hint_at == EPOCH + timedelta(seconds=61)
    # A player-requested hint right after should be rate-limited, not double tier 2.
    denied = request_hint(session, small_room, "puzzle_a", now=EPOCH + timedelta(seconds=62))
    assert denied.denial_reason == HintDenialReason.RATE_LIMITED


def test_nudge_never_fires_once_a_hint_was_explicitly_requested(session, small_room):
    request_hint(session, small_room, "puzzle_a", now=EPOCH)
    # Even if this puzzle goes idle for a long time afterward, the nudge
    # mechanism must not auto-advance it to tier 2 -- that's the player's call.
    nudge = check_nudge(session, small_room, now=EPOCH + timedelta(hours=1))
    assert nudge is None or nudge[0] != "puzzle_a"


def test_nudge_skips_solved_puzzles(session, small_room):
    mark_solved(session, "puzzle_a", now=EPOCH)
    mark_solved(session, "puzzle_b", now=EPOCH)
    assert check_nudge(session, small_room, now=EPOCH + timedelta(hours=1)) is None


def test_nudge_picks_lowest_order_puzzle_first(session, small_room):
    nudge = check_nudge(session, small_room, now=EPOCH + timedelta(seconds=61))
    assert nudge is not None
    assert nudge[0] == "puzzle_a"  # order=1, before puzzle_b's order=2


def test_time_remaining_before_game_started_is_full_duration(small_room):
    from orchestrator.game_state import SessionState, TeamInfo

    not_started = SessionState(
        session_id="s2",
        room_id=small_room.room_id,
        team=TeamInfo(team_name="Checked-in but not arrived", group_size=2),
        duration_min=small_room.duration_min,
    )
    assert not_started.started_at is None
    assert time_remaining_seconds(not_started, now=EPOCH) == small_room.duration_min * 60
    # Still full duration even a long time "after" check-in -- the clock hasn't started.
    assert time_remaining_seconds(not_started, now=EPOCH + timedelta(days=1)) == small_room.duration_min * 60


def test_start_game_begins_the_countdown(small_room):
    from orchestrator.game_state import SessionState, TeamInfo

    fresh = SessionState(
        session_id="s3",
        room_id=small_room.room_id,
        team=TeamInfo(team_name="Walking In Now", group_size=2),
        duration_min=small_room.duration_min,
    )
    start_game(fresh, now=EPOCH)
    assert fresh.started_at == EPOCH
    assert time_remaining_seconds(fresh, now=EPOCH + timedelta(minutes=5)) == (small_room.duration_min - 5) * 60


def test_start_game_is_idempotent(small_room):
    from orchestrator.game_state import SessionState, TeamInfo

    fresh = SessionState(
        session_id="s4",
        room_id=small_room.room_id,
        team=TeamInfo(team_name="Walking In Now", group_size=2),
        duration_min=small_room.duration_min,
    )
    start_game(fresh, now=EPOCH)
    start_game(fresh, now=EPOCH + timedelta(minutes=10))  # e.g. a second presence pulse
    assert fresh.started_at == EPOCH  # clock was not reset


def test_nudge_never_fires_before_game_started(small_room):
    from orchestrator.game_state import SessionState, TeamInfo

    not_started = SessionState(
        session_id="s5",
        room_id=small_room.room_id,
        team=TeamInfo(team_name="Checked-in but not arrived", group_size=2),
        duration_min=small_room.duration_min,
    )
    assert check_nudge(not_started, small_room, now=EPOCH + timedelta(hours=1)) is None
