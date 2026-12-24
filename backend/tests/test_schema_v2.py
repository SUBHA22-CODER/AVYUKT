"""Event format 2.0: severity, optional location, health events, simulated data."""

import pytest

from test_api import (  # noqa: F401  (client and clock are fixtures)
    ADMIN_AUTH, AUTH, client, clock, code, event, heartbeat, nearby, send,
)

ID = "0b8f3c1e-6a0e-4a55-9a52-6a1f2f2b7c01"


def event2(at=0, ttl=60, **changes):
    return event(at, ttl) | {
        "schema_version": "2.0", "event_id": ID, "severity": "HIGH",
        "location_quality": "NODE_POSITION",
    } | changes


def no_gps(**changes):
    return event2(latitude=None, longitude=None, location_quality="UNKNOWN", **changes)


def listed(client):
    return client.get("/api/v1/events", headers=ADMIN_AUTH).json()["events"]


def test_new_event_reaches_the_rider_with_severity(client):
    assert send(client, event2()).status_code == 201
    found = nearby(client)["events"][0]
    assert found["alert"] is True
    assert (found["severity"], found["location_quality"]) == ("HIGH", "NODE_POSITION")
    assert found["simulated"] is False


@pytest.mark.parametrize("changes, severity", [
    ({}, "HIGH"),
    ({"validation_state": "CANDIDATE"}, "LOW"),
    ({"lane_occupied": None}, "MEDIUM"),
    ({"event_type": "visibility_degradation", "visibility_class": "REDUCED"}, "MEDIUM"),
    ({"event_type": "visibility_degradation", "visibility_class": "SEVERE"}, "HIGH"),
])
def test_old_events_are_accepted_and_given_a_severity(client, changes, severity):
    assert send(client, event(**changes)).status_code == 201
    stored = listed(client)[0]
    assert (stored["severity"], stored["location_quality"]) == (severity, "NODE_POSITION")


def test_event_without_gps_is_stored_but_never_reaches_a_rider(client):
    assert send(client, no_gps()).status_code == 201
    stored = listed(client)[0]
    assert (stored["latitude"], stored["longitude"]) == (None, None)
    assert nearby(client)["events"] == []
    assert nearby(client, latitude=0, longitude=0)["events"] == []


def test_health_event_never_reaches_a_rider(client):
    payload = event2(event_type="camera_health", health_state="FROZEN", severity="MEDIUM",
                     lane_occupied=None)
    assert send(client, payload).status_code == 201
    assert listed(client)[0]["health_state"] == "FROZEN"
    assert nearby(client)["events"] == []


def test_simulated_flag_and_evidence_are_kept(client):
    send(client, event2(simulated=True, evidence={"frames": 6, "range_m": 18.5}))
    assert nearby(client)["events"][0]["simulated"] is True
    assert listed(client)[0]["evidence"] == {"frames": 6, "range_m": 18.5}


@pytest.mark.parametrize("changes", [
    {"location_quality": None},
    {"latitude": None},                                  # half a position
    {"latitude": None, "longitude": None},               # quality claims a position
    {"location_quality": "UNKNOWN"},                     # position without quality
    {"location_accuracy_m": 0},
    {"severity": "EXTREME"}, {"severity": None},
    {"event_id": "E1"},
    {"health_state": "FROZEN"},                          # not a health event
    {"event_type": "camera_health"},                     # no health state
    {"event_type": "node_health", "health_state": "RESTARTED", "visibility_class": "SEVERE"},
    {"source_type": "satellite"},
    {"evidence": {f"k{i}": 1 for i in range(21)}},
    {"evidence": {"image": "x" * 200}},
])
def test_bad_new_events_are_rejected(client, changes):
    assert code(send(client, event2(**changes))) == (422, "INVALID_PAYLOAD")
    assert listed(client) == []


def test_missing_location_quality_is_rejected(client):
    payload = event2()
    del payload["location_quality"]
    assert code(send(client, payload)) == (422, "INVALID_PAYLOAD")


def test_accuracy_without_a_position_is_rejected(client):
    assert code(send(client, no_gps(location_accuracy_m=5))) == (422, "INVALID_PAYLOAD")


def beat(client, **changes):
    payload = heartbeat(schema_version="2.0", mode="mobile", latitude=None, longitude=None)
    return client.post("/api/v1/nodes/heartbeat", json=payload | changes, headers=AUTH)


def test_mobile_heartbeat_has_no_position_and_is_not_coverage(client):
    assert beat(client, camera_id="phone-1").status_code == 200
    node = client.get("/api/v1/nodes", headers=ADMIN_AUTH).json()["nodes"][0]
    assert (node["mode"], node["camera_id"], node["latitude"]) == ("mobile", "phone-1", None)
    assert nearby(client)["coverage"] == "NONE"


def test_mobile_heartbeat_with_a_position_is_refused(client):
    """It would let the server follow a rider."""
    assert code(beat(client, latitude=22.57, longitude=88.36)) == (422, "INVALID_PAYLOAD")


def test_roadside_heartbeat_needs_a_position(client):
    assert code(beat(client, mode="roadside")) == (422, "INVALID_PAYLOAD")


def test_same_event_sent_ten_times_is_stored_once(client):
    answers = [send(client, event2()) for _ in range(10)]
    assert [a.status_code for a in answers] == [201] + [200] * 9
    stored = client.get("/api/v1/events", headers=ADMIN_AUTH).json()["events"]
    assert [e["event_id"] for e in stored] == [ID]


@pytest.mark.parametrize("state, status", [("STALE", 200), (None, 200), ("somewhere", 422)])
def test_heartbeat_says_whether_the_node_knows_its_position(client, state, status):
    beat = heartbeat(schema_version="2.0", mode="mobile", latitude=None, longitude=None,
                     location_state=state)
    assert client.post("/api/v1/nodes/heartbeat", json=beat, headers=AUTH).status_code == status
