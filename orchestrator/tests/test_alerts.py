from __future__ import annotations

from fastapi.testclient import TestClient


def test_connectivity_alert_relays_to_staff(client: TestClient):
    with client.websocket_connect("/ws/staff") as staff_ws:
        resp = client.post(
            "/connectivity_alert", json={"source": "kiosk", "message": "LiveKit room disconnected"}
        )
        assert resp.status_code == 204
        assert staff_ws.receive_json() == {
            "type": "connectivity_alert",
            "source": "kiosk",
            "message": "LiveKit room disconnected",
        }


def test_connectivity_alert_rejects_unknown_source(client: TestClient):
    resp = client.post("/connectivity_alert", json={"source": "mystery", "message": "x"})
    assert resp.status_code == 422
