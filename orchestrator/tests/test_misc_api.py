from __future__ import annotations

from fastapi.testclient import TestClient


def test_config_reports_transcripts_disabled_by_default(client: TestClient):
    resp = client.get("/config")
    assert resp.status_code == 200
    assert resp.json() == {"transcripts_enabled": False}


def test_current_session_is_null_before_any_checkin(client: TestClient):
    resp = client.get("/sessions/current")
    assert resp.status_code == 200
    assert resp.json() == {"session_id": None}


def test_current_session_reflects_latest_checkin(client: TestClient, session_id: str):
    resp = client.get("/sessions/current")
    assert resp.json() == {"session_id": session_id}


def test_current_session_survives_game_start(client: TestClient, session_id: str):
    client.post(f"/sessions/{session_id}/start")
    resp = client.get("/sessions/current")
    assert resp.json() == {"session_id": session_id}


def test_current_session_clears_on_end(client: TestClient, session_id: str):
    client.post(f"/sessions/{session_id}/end")
    resp = client.get("/sessions/current")
    assert resp.json() == {"session_id": None}


def test_current_session_updates_on_reset(client: TestClient, session_id: str):
    new_status = client.post(f"/sessions/{session_id}/reset").json()
    resp = client.get("/sessions/current")
    assert resp.json() == {"session_id": new_status["session_id"]}
    assert new_status["session_id"] != session_id


def test_staff_verify_accepts_correct_default_passcode(client: TestClient):
    resp = client.post("/auth/staff/verify", json={"passcode": "change-me-221b"})
    assert resp.status_code == 204


def test_staff_verify_rejects_wrong_passcode(client: TestClient):
    resp = client.post("/auth/staff/verify", json={"passcode": "wrong"})
    assert resp.status_code == 401
