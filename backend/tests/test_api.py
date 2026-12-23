from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from avyukt_backend.app import Settings, create_app

KEY, OTHER, ADMIN = "node-one-key-000001", "node-two-key-000002", "admin-token-0000003"
START = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
AUTH = {"Authorization": f"Bearer {KEY}"}
ADMIN_AUTH = {"Authorization": f"Bearer {ADMIN}"}


class Clock:
    def __init__(self):
        self.now = START.timestamp()

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(tmp_path, clock):
    settings = Settings({"NODE-01": KEY, "NODE-02": OTHER}, ADMIN, str(tmp_path / "t.db"))
    with TestClient(create_app(settings, clock)) as client:
        yield client


def event(at=0, ttl=60, **changes):
    observed = START + timedelta(seconds=at)
    return {
        "schema_version": "1.0", "event_id": "E1", "node_id": "NODE-01",
        "event_type": "stationary_obstruction", "source_type": "roadside_camera",
        "latitude": 22.57, "longitude": 88.36, "road_direction_deg": 180,
        "confidence": 0.8, "validation_state": "CONFIRMED", "lane_occupied": True,
        "detector_version": "test", "observed_at": observed.isoformat(),
        "created_at": observed.isoformat(),
        "expires_at": (observed + timedelta(seconds=ttl)).isoformat(),
    } | changes


def heartbeat(**changes):
    return {
        "schema_version": "1.0", "node_id": "NODE-01", "latitude": 22.57,
        "longitude": 88.36, "software_version": "test",
        "sent_at": START.isoformat(), "camera_state": "ONLINE",
    } | changes


def send(client, payload, headers=AUTH):
    return client.post("/api/v1/events", json=payload, headers=headers)


def nearby(client, **changes):
    # About 550 m north of the hazard, riding south towards it.
    rider = {"latitude": 22.575, "longitude": 88.36, "accuracy_m": 10,
             "heading_deg": 180, "speed_mps": 12} | changes
    response = client.post("/api/v1/events/nearby", json=rider)
    assert response.status_code == 200, response.text
    return response.json()


def code(response):
    return response.status_code, response.json()["error"]["code"]


def test_event_reaches_only_the_approaching_rider(client):
    assert send(client, event()).status_code == 201
    found = nearby(client)["events"]
    assert [e["alert"] for e in found] == [True]
    assert found[0]["match"] == "MATCH"
    assert found[0]["message"].startswith("Caution. Possible")
    assert "node_id" not in found[0]
    assert nearby(client, heading_deg=0)["events"] == []


def test_event_expires_by_server_time(client, clock):
    send(client, event())
    clock.now += 59
    assert nearby(client)["events"]
    clock.now += 1
    assert nearby(client)["events"] == []
    listed = client.get("/api/v1/events", headers=ADMIN_AUTH).json()["events"][0]
    assert [s["state"] for s in listed["history"]] == ["CONFIRMED", "EXPIRED"]


def test_lifecycle_updates_and_closes(client, clock):
    send(client, event(validation_state="CANDIDATE"))
    assert nearby(client)["events"][0]["alert"] is False
    clock.now += 10
    assert send(client, event(at=10)).json()["result"] == "updated"
    assert nearby(client)["events"][0]["alert"] is True
    clock.now += 5
    send(client, event(at=15, validation_state="CLEARED"))
    assert nearby(client)["events"] == []
    clock.now += 5
    assert code(send(client, event(at=20))) == (409, "EVENT_CLOSED")


def test_expired_event_can_be_renewed_after_an_outage(client, clock):
    send(client, event())
    clock.now += 90
    assert nearby(client)["events"] == []
    assert send(client, event(at=90)).status_code == 200
    assert nearby(client)["events"]


def test_duplicates_and_late_copies_change_nothing(client, clock):
    send(client, event())
    clock.now += 10
    send(client, event(at=10, validation_state="CLEARED"))
    for late in (event(), event(at=10)):
        assert send(client, late).json()["result"] == "duplicate"
    assert nearby(client)["events"] == []


@pytest.mark.parametrize("payload, expected", [
    (event(at=-90, ttl=60), (410, "EVENT_EXPIRED")),
    (event(at=-200, ttl=400), (410, "EVENT_TOO_OLD")),
    (event(at=60), (422, "FUTURE_TIMESTAMP")),
    (event(ttl=3600), (422, "TTL_TOO_LONG")),
    (event(ttl=0), (422, "INVALID_PAYLOAD")),
    (event(latitude=91), (422, "INVALID_PAYLOAD")),
    (event(confidence=1.1), (422, "INVALID_PAYLOAD")),
    (event(road_direction_deg=360), (422, "INVALID_PAYLOAD")),
    (event(event_type="earthquake"), (422, "INVALID_PAYLOAD")),
    (event(schema_version="2.0"), (422, "INVALID_PAYLOAD")),
    (event(observed_at="2026-12-22T12:00:00"), (422, "INVALID_PAYLOAD")),
    (event(visibility_class="SEVERE"), (422, "INVALID_PAYLOAD")),
    (event(surprise=1), (422, "INVALID_PAYLOAD")),
])
def test_bad_events_are_rejected(client, payload, expected):
    assert code(send(client, payload)) == expected
    assert client.get("/api/v1/events", headers=ADMIN_AUTH).json()["events"] == []


def test_authentication(client):
    assert code(send(client, event(), {})) == (401, "UNAUTHORIZED")
    other = {"Authorization": f"Bearer {OTHER}"}
    assert code(send(client, event(), other)) == (403, "WRONG_NODE")
    send(client, event())
    assert code(send(client, event(at=1, node_id="NODE-02"), other)) == (409, "EVENT_ID_IN_USE")
    for path in ("/api/v1/nodes", "/api/v1/events"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=AUTH).status_code == 401


def test_coverage_and_node_status(client, clock):
    assert nearby(client)["coverage"] == "NONE"
    post = lambda beat: client.post("/api/v1/nodes/heartbeat", json=beat, headers=AUTH)
    assert post(heartbeat()).status_code == 200
    assert nearby(client)["coverage"] == "ACTIVE"
    post(heartbeat(camera_state="FROZEN"))
    assert nearby(client)["coverage"] == "DEGRADED"
    clock.now += 21
    assert nearby(client)["coverage"] == "NONE"
    node = client.get("/api/v1/nodes", headers=ADMIN_AUTH).json()["nodes"][0]
    assert node["online"] is False


def test_limits(client):
    assert code(client.post("/api/v1/events", content=b"x" * 20_000, headers=AUTH)) == (
        413, "PAYLOAD_TOO_LARGE")
    for _ in range(600):
        nearby(client)
    body = {"latitude": 0, "longitude": 0, "accuracy_m": 5}
    assert code(client.post("/api/v1/events/nearby", json=body)) == (429, "RATE_LIMITED")


def test_database_failure_is_not_acknowledged(tmp_path, clock):
    settings = Settings({"NODE-01": KEY}, ADMIN, str(tmp_path / "t.db"))
    with TestClient(create_app(settings, clock)) as client:
        import sqlite3
        with sqlite3.connect(tmp_path / "t.db") as db:
            db.execute("DROP TABLE event_state_history")
        assert code(send(client, event())) == (503, "DATABASE_UNAVAILABLE")


def test_rider_errors_do_not_echo_location(client):
    body = {"latitude": 912.345, "longitude": 88, "accuracy_m": 5}
    assert "912.345" not in client.post("/api/v1/events/nearby", json=body).text


@pytest.mark.parametrize("keys, admin", [
    ({}, ADMIN), ({"N": "short"}, ADMIN), ({"N": KEY}, ""), ({"N": KEY}, KEY),
])
def test_weak_settings_are_refused(keys, admin):
    with pytest.raises(ValueError):
        Settings(keys, admin)
