"""Unit tests for the mute-watch loop against fake session/client doubles --
no real AgentSession or LiveKit connection needed to verify the on-change
behavior (set_audio_enabled calls, interrupt-only-on-mute)."""

from __future__ import annotations

import asyncio

import pytest

from agent.agent import _mute_watch_loop

POLL_INTERVAL = 0.03


class FakeAudioIO:
    def __init__(self) -> None:
        self.enabled_history: list[bool] = []

    def set_audio_enabled(self, enabled: bool) -> None:
        self.enabled_history.append(enabled)


class FakeSession:
    def __init__(self) -> None:
        self.input = FakeAudioIO()
        self.output = FakeAudioIO()
        self.interrupt_calls = 0

    async def interrupt(self) -> None:
        self.interrupt_calls += 1


class FakeClient:
    def __init__(self, muted_sequence: list[bool]) -> None:
        self._sequence = muted_sequence
        self._index = 0

    async def is_muted(self) -> bool:
        value = self._sequence[min(self._index, len(self._sequence) - 1)]
        self._index += 1
        return value


async def _run_loop_briefly(session: FakeSession, client, iterations: float) -> None:
    # Fakes are structurally compatible (duck-typed) with what _mute_watch_loop
    # actually calls (input/output.set_audio_enabled, interrupt, is_muted), but
    # not nominally AgentSession/OrchestratorClient -- hence the ignore.
    task = asyncio.create_task(_mute_watch_loop(session, client, POLL_INTERVAL))  # type: ignore[arg-type]
    await asyncio.sleep(POLL_INTERVAL * iterations)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def test_mute_disables_input_and_output_and_interrupts():
    session = FakeSession()
    client = FakeClient([True] * 10)
    await _run_loop_briefly(session, client, 2.5)

    assert session.input.enabled_history[0] is False
    assert session.output.enabled_history[0] is False
    assert session.interrupt_calls == 1  # only on the transition, not every poll


async def test_unmute_after_mute_restores_audio():
    session = FakeSession()
    client = FakeClient([True, True, False, False, False])
    await _run_loop_briefly(session, client, 4.5)

    assert session.input.enabled_history == [False, True]
    assert session.output.enabled_history == [False, True]
    assert session.interrupt_calls == 1  # never interrupts on unmute


async def test_no_change_means_no_redundant_calls():
    session = FakeSession()
    client = FakeClient([False] * 10)
    await _run_loop_briefly(session, client, 3.5)

    assert session.input.enabled_history == []
    assert session.output.enabled_history == []
    assert session.interrupt_calls == 0


async def test_is_muted_errors_do_not_kill_the_loop():
    session = FakeSession()

    calls = {"n": 0}

    class FlakyClient:
        async def is_muted(self) -> bool:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("transient network error")
            return True

    await _run_loop_briefly(session, FlakyClient(), 3.5)
    assert session.output.enabled_history == [False]


if __name__ == "__main__":
    pytest.main([__file__])
