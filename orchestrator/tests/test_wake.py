from __future__ import annotations

from pathlib import Path

import pytest

import orchestrator.wake as wake_module
from orchestrator.config import Settings
from orchestrator.sessions import CheckInInfo, SessionManager
from orchestrator.store import SessionStore

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class RecordingHub:
    """Stands in for ConnectionHub so tests can inspect what would have been
    pushed to the kiosk/staff sockets without any real WebSocket connections."""

    def __init__(self) -> None:
        self.kiosk_messages: list[dict] = []
        self.staff_messages: list[dict] = []

    async def send_to_kiosk(self, message: dict) -> None:
        self.kiosk_messages.append(message)

    async def send_to_staff(self, message: dict) -> None:
        self.staff_messages.append(message)


@pytest.fixture
async def manager(tmp_path: Path) -> SessionManager:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        livekit_url="",
        livekit_api_key="",
        livekit_api_secret="",
        orchestrator_db_path=tmp_path / "t.sqlite3",
        rooms_dir=REPO_ROOT / "rooms",
    )
    store = SessionStore(settings.orchestrator_db_path)
    mgr = SessionManager(settings, store)
    await mgr.start()
    return mgr


async def test_wake_with_no_pending_session_is_a_noop(manager: SessionManager):
    hub = RecordingHub()
    result = await wake_module.wake_pending_session(manager._settings, manager, hub)  # type: ignore[arg-type]
    assert result is None
    assert hub.kiosk_messages == []
    assert hub.staff_messages == []


async def test_wake_happy_path_starts_game_dispatches_and_pushes(
    manager: SessionManager, monkeypatch: pytest.MonkeyPatch
):
    session = await manager.create_session(
        CheckInInfo(room_id="manor", team_name="The Testers", group_size=3)
    )
    assert manager.pending_session_id() == session.session_id

    async def fake_create_room(settings, session_id: str) -> str:
        return f"holmes-{session_id}"

    def fake_mint_token(settings, session_id: str) -> str:
        return "fake-jwt-token"

    monkeypatch.setattr(wake_module, "create_room_and_dispatch_agent", fake_create_room)
    monkeypatch.setattr(wake_module, "mint_kiosk_token", fake_mint_token)

    hub = RecordingHub()
    woken_id = await wake_module.wake_pending_session(manager._settings, manager, hub)  # type: ignore[arg-type]

    assert woken_id == session.session_id
    assert manager.pending_session_id() is None  # no longer pending once woken
    assert manager.get(session.session_id).started_at is not None

    assert len(hub.kiosk_messages) == 1
    kiosk_msg = hub.kiosk_messages[0]
    assert kiosk_msg["type"] == "wake"
    assert kiosk_msg["session_id"] == session.session_id
    assert kiosk_msg["room_name"] == f"holmes-{session.session_id}"
    assert kiosk_msg["token"] == "fake-jwt-token"
    assert kiosk_msg["team_name"] == "The Testers"

    assert hub.staff_messages == [{"type": "session_started", "session_id": session.session_id}]


async def test_wake_is_safe_to_call_again_after_already_woken(
    manager: SessionManager, monkeypatch: pytest.MonkeyPatch
):
    await manager.create_session(CheckInInfo(room_id="manor", team_name="The Testers", group_size=3))
    monkeypatch.setattr(wake_module, "create_room_and_dispatch_agent", lambda s, sid: _async_str(f"holmes-{sid}"))
    monkeypatch.setattr(wake_module, "mint_kiosk_token", lambda s, sid: "tok")

    hub = RecordingHub()
    await wake_module.wake_pending_session(manager._settings, manager, hub)  # type: ignore[arg-type]
    # A second presence pulse after wake has nothing pending to wake -- no crash,
    # no duplicate dispatch.
    second = await wake_module.wake_pending_session(manager._settings, manager, hub)  # type: ignore[arg-type]
    assert second is None
    assert len(hub.kiosk_messages) == 1


async def _async_str(value: str) -> str:
    return value
