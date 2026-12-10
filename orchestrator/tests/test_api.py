from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def test_health(client: TestClient):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["mqtt_enabled"] is False  # test fixture never enables it
    assert body["livekit_configured"] is False  # test fixture never sets LiveKit creds


def test_list_rooms_includes_manor(client: TestClient):
    assert "manor" in client.get("/rooms").json()


def test_check_in_creates_session_with_rooms_puzzles(client: TestClient):
    resp = client.post(
        "/sessions",
        json={"room_id": "manor", "team_name": "The Holmesians", "group_size": 4},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["team_name"] == "The Holmesians"
    assert body["room_title"] == "The Blackwood Manor Affair"
    assert len(body["puzzles"]) == 4
    assert all(p["tier_unlocked"] == 0 and not p["solved"] for p in body["puzzles"])
    assert body["time_remaining_seconds"] == pytest.approx(45 * 60, abs=2)
    assert body["started"] is False  # checked in, but presence hasn't woken Holmes yet


def test_start_endpoint_begins_the_countdown_and_wakes_the_kiosk(
    client: TestClient, session_id: str, monkeypatch: pytest.MonkeyPatch
):
    import orchestrator.wake as wake_module

    async def fake_create_room(settings, sid: str) -> str:
        return f"holmes-{sid}"

    monkeypatch.setattr(wake_module, "create_room_and_dispatch_agent", fake_create_room)
    monkeypatch.setattr(wake_module, "mint_kiosk_token", lambda settings, sid: "fake-token")

    before = client.get(f"/sessions/{session_id}").json()
    assert before["started"] is False

    with client.websocket_connect("/ws/kiosk") as ws:
        resp = client.post(f"/sessions/{session_id}/start")
        assert resp.status_code == 200
        assert resp.json()["started"] is True
        # "Start now" must do the *full* wake -- not just flip started_at --
        # or the kiosk is left showing dormant with no agent ever dispatched.
        message = ws.receive_json()
        assert message == {
            "type": "wake",
            "session_id": session_id,
            "room_name": f"holmes-{session_id}",
            "livekit_url": "",
            "token": "fake-token",
            "team_name": "The Testers",
        }

    # calling it again (e.g. staff double-clicking) must not reset the timer
    # or dispatch a second time -- nothing is pending anymore.
    again = client.post(f"/sessions/{session_id}/start")
    assert again.json()["time_remaining_seconds"] == pytest.approx(
        resp.json()["time_remaining_seconds"], abs=2
    )


def test_start_without_livekit_configured_is_503(client: TestClient, session_id: str):
    # The test client fixture never sets LIVEKIT_URL/KEY/SECRET.
    resp = client.post(f"/sessions/{session_id}/start")
    assert resp.status_code == 503


def test_start_unknown_session_is_404(client: TestClient):
    assert client.post("/sessions/does-not-exist/start").status_code == 404


def test_check_in_unknown_room_is_400(client: TestClient):
    resp = client.post("/sessions", json={"room_id": "nonexistent", "team_name": "X", "group_size": 2})
    assert resp.status_code == 400


def test_unknown_session_is_404(client: TestClient):
    assert client.get("/sessions/does-not-exist").status_code == 404
    assert client.get("/sessions/does-not-exist/time_remaining").status_code == 404
    assert client.post("/sessions/does-not-exist/puzzles/x/hint").status_code == 404


def test_hint_flow_tier_order_and_rate_limit(client: TestClient, session_id: str):
    first = client.post(f"/sessions/{session_id}/puzzles/scorched_letter/hint")
    assert first.status_code == 200
    body = first.json()
    assert body["ok"] is True
    assert body["tier"] == 1
    assert "atlas" not in body["text"].lower()  # tier 2 content must not leak into tier 1

    second = client.post(f"/sessions/{session_id}/puzzles/scorched_letter/hint")
    body2 = second.json()
    assert body2["ok"] is False
    assert body2["denial_reason"] == "rate_limited"
    assert body2["text"] is None


def test_mark_solved_blocks_further_hints(client: TestClient, session_id: str):
    resp = client.post(f"/sessions/{session_id}/puzzles/scorched_letter/solved")
    assert resp.status_code == 204

    hint = client.post(f"/sessions/{session_id}/puzzles/scorched_letter/hint")
    assert hint.json()["denial_reason"] == "solved"

    status = client.get(f"/sessions/{session_id}").json()
    puzzle = next(p for p in status["puzzles"] if p["id"] == "scorched_letter")
    assert puzzle["solved"] is True


def test_first_hint_pushes_amused_emotion_to_kiosk(client: TestClient, session_id: str):
    with client.websocket_connect("/ws/kiosk") as ws:
        client.post(f"/sessions/{session_id}/puzzles/scorched_letter/hint")
        assert ws.receive_json() == {"type": "emotion", "emotion": "amused"}


def test_rate_limited_hint_pushes_impatient_emotion_to_kiosk(client: TestClient, session_id: str):
    client.post(f"/sessions/{session_id}/puzzles/scorched_letter/hint")  # tier 1, starts cooldown
    with client.websocket_connect("/ws/kiosk") as ws:
        client.post(f"/sessions/{session_id}/puzzles/scorched_letter/hint")  # rate-limited
        assert ws.receive_json() == {"type": "emotion", "emotion": "impatient"}


def test_solving_every_puzzle_pushes_triumphant_and_notifies_staff(client: TestClient, session_id: str):
    status = client.get(f"/sessions/{session_id}").json()
    puzzle_ids = [p["id"] for p in status["puzzles"]]

    with (
        client.websocket_connect("/ws/kiosk") as kiosk_ws,
        client.websocket_connect("/ws/staff") as staff_ws,
    ):
        for puzzle_id in puzzle_ids[:-1]:
            client.post(f"/sessions/{session_id}/puzzles/{puzzle_id}/solved")
        client.post(f"/sessions/{session_id}/puzzles/{puzzle_ids[-1]}/solved")

        assert kiosk_ws.receive_json() == {"type": "emotion", "emotion": "triumphant"}
        assert staff_ws.receive_json() == {"type": "all_solved", "session_id": session_id}


def test_end_session_pushes_sleep_to_kiosk_and_staff(client: TestClient, session_id: str):
    with (
        client.websocket_connect("/ws/kiosk") as kiosk_ws,
        client.websocket_connect("/ws/staff") as staff_ws,
    ):
        client.post(f"/sessions/{session_id}/end")
        assert kiosk_ws.receive_json() == {"type": "sleep", "session_id": session_id}
        assert staff_ws.receive_json() == {"type": "session_ended", "session_id": session_id}


def test_agent_state_relay_reaches_kiosk(client: TestClient, session_id: str):
    with client.websocket_connect("/ws/kiosk") as ws:
        resp = client.post(f"/sessions/{session_id}/agent_state", json={"state": "listening"})
        assert resp.status_code == 204
        assert ws.receive_json() == {"type": "agent_state", "state": "listening"}


def test_agent_state_unknown_session_is_404(client: TestClient):
    resp = client.post("/sessions/does-not-exist/agent_state", json={"state": "idle"})
    assert resp.status_code == 404


def test_agent_state_rejects_invalid_state_value(client: TestClient, session_id: str):
    resp = client.post(f"/sessions/{session_id}/agent_state", json={"state": "nonsense"})
    assert resp.status_code == 422


def test_mute_endpoint(client: TestClient, session_id: str):
    assert client.post(f"/sessions/{session_id}/mute", json={"muted": True}).status_code == 204
    assert client.get(f"/sessions/{session_id}").json()["muted"] is True


def test_end_session_blocks_hints(client: TestClient, session_id: str):
    assert client.post(f"/sessions/{session_id}/end").status_code == 204
    hint = client.post(f"/sessions/{session_id}/puzzles/scorched_letter/hint")
    assert hint.json()["denial_reason"] == "session_ended"


def test_reset_creates_new_session_with_fresh_timer(client: TestClient, session_id: str):
    client.post(f"/sessions/{session_id}/puzzles/scorched_letter/hint")
    resp = client.post(f"/sessions/{session_id}/reset")
    assert resp.status_code == 200
    new_session = resp.json()
    assert new_session["session_id"] != session_id
    assert all(p["tier_unlocked"] == 0 for p in new_session["puzzles"])

    # the old session is now ended
    assert client.get(f"/sessions/{session_id}").json()["ended"] is True


def test_public_context_never_contains_hint_text(client: TestClient, session_id: str):
    manor = json.loads((REPO_ROOT / "rooms" / "manor.json").read_text(encoding="utf-8"))
    all_tier_texts = [t["text"] for p in manor["puzzles"] for t in p["tiers"]]

    body = client.get(f"/sessions/{session_id}/public_context").json()
    serialized = json.dumps(body)
    for tier_text in all_tier_texts:
        assert tier_text not in serialized, f"leaked hint text in public_context: {tier_text!r}"

    assert body["team_name"] == "The Testers"
    assert len(body["puzzles"]) == 4


def test_transcript_disabled_by_default_returns_empty(client: TestClient, session_id: str):
    # TRANSCRIPTS_ENABLED defaults to False; appended lines are silently dropped.
    resp = client.get(f"/sessions/{session_id}/transcript")
    assert resp.status_code == 200
    assert resp.json() == []


def test_pending_nudge_is_null_immediately_after_checkin(client: TestClient, session_id: str):
    resp = client.get(f"/sessions/{session_id}/pending_nudge")
    assert resp.status_code == 200
    assert resp.json() == {"puzzle_id": None, "text": None}


def test_dev_presence_with_no_checked_in_team_is_a_noop(client: TestClient):
    resp = client.post("/dev/presence")
    assert resp.status_code == 200
    assert resp.json() == {"woke_session_id": None}


def test_dev_presence_without_livekit_configured_returns_503(client: TestClient, session_id: str):
    # The test client fixture never sets LIVEKIT_URL/KEY/SECRET.
    resp = client.post("/dev/presence")
    assert resp.status_code == 503


def test_dev_button_same_path_as_presence(client: TestClient, session_id: str):
    resp = client.post("/dev/button")
    assert resp.status_code == 503  # same LiveKitNotConfigured path, proving it's the same flow


def test_dev_presence_pushes_wake_message_to_kiosk_websocket(
    client: TestClient, session_id: str, monkeypatch: pytest.MonkeyPatch
):
    import orchestrator.wake as wake_module

    async def fake_create_room(settings, sid: str) -> str:
        return f"holmes-{sid}"

    monkeypatch.setattr(wake_module, "create_room_and_dispatch_agent", fake_create_room)
    monkeypatch.setattr(wake_module, "mint_kiosk_token", lambda settings, sid: "fake-token")

    with client.websocket_connect("/ws/kiosk") as ws:
        resp = client.post("/dev/presence")
        assert resp.status_code == 200
        assert resp.json() == {"woke_session_id": session_id}

        message = ws.receive_json()
        assert message["type"] == "wake"
        assert message["session_id"] == session_id
        assert message["room_name"] == f"holmes-{session_id}"
        assert message["token"] == "fake-token"
        assert message["team_name"] == "The Testers"


def test_staff_websocket_receives_session_started(
    client: TestClient, session_id: str, monkeypatch: pytest.MonkeyPatch
):
    import orchestrator.wake as wake_module

    async def fake_create_room(settings, sid: str) -> str:
        return f"holmes-{sid}"

    monkeypatch.setattr(wake_module, "create_room_and_dispatch_agent", fake_create_room)
    monkeypatch.setattr(wake_module, "mint_kiosk_token", lambda settings, sid: "fake-token")

    with client.websocket_connect("/ws/staff") as ws:
        client.post("/dev/presence")
        message = ws.receive_json()
        assert message == {"type": "session_started", "session_id": session_id}
