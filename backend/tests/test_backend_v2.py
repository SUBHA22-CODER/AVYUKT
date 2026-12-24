"""Late events, node registration, operator actions and grouping, on both databases."""

import uuid

import pytest
from fastapi.testclient import TestClient
from test_api import (  # noqa: F401  (client and clock are fixtures)
    ADMIN, ADMIN_AUTH, AUTH, KEY, OTHER, Settings, client, clock, code, event, heartbeat,
    nearby, send,
)
from test_schema_v2 import ID, event2, listed

from avyukt_backend.app import create_app

OTHER_AUTH = {"Authorization": f"Bearer {OTHER}"}
DAY = 86400


def new_id():
    return str(uuid.uuid4())


# --- Late events -------------------------------------------------------------

def test_late_event_that_is_still_valid_warns_riders(client, clock):
    clock.now += 400
    assert send(client, event2(at=0, ttl=600)).status_code == 201
    found = nearby(client)["events"][0]
    assert found["alert"] and found["age_s"] == 400 and found["expires_in_s"] == 200


def test_event_that_arrives_after_expiry_is_kept_as_history_only(client, clock):
    clock.now += 3600
    answer = send(client, event2(at=0, ttl=600))
    assert (answer.status_code, answer.json()["result"]) == (201, "stored_expired")
    assert nearby(client)["events"] == []
    [stored] = listed(client)
    assert (stored["state"], [s["state"] for s in stored["history"]]) == (
        "EXPIRED", ["CONFIRMED", "EXPIRED"])


def test_event_older_than_the_storage_period_is_refused(client, clock):
    clock.now += 8 * DAY
    assert code(send(client, event2(at=0, ttl=600))) == (410, "EVENT_TOO_OLD")


def test_late_old_copy_does_not_reopen_a_closed_event(client, clock):
    send(client, event2())
    clock.now += 30
    send(client, event2(at=30, validation_state="CLEARED"))
    clock.now += 300
    assert send(client, event2(at=10, ttl=600)).json()["result"] == "duplicate"
    assert nearby(client)["events"] == []


# --- Registration ------------------------------------------------------------

def register(client, node_id="BIKE-07", headers=ADMIN_AUTH):
    return client.post("/api/v1/nodes/register", json={"node_id": node_id}, headers=headers)


def test_registered_node_can_send_until_it_is_revoked(client):
    answer = register(client)
    assert answer.status_code == 201
    auth = {"Authorization": f"Bearer {answer.json()['key']}"}
    assert send(client, event2(node_id="BIKE-07"), auth).status_code == 201
    assert code(send(client, event2(event_id=new_id()), auth)) == (403, "WRONG_NODE")
    assert client.delete("/api/v1/nodes/BIKE-07/key", headers=ADMIN_AUTH).status_code == 200
    assert code(send(client, event2(node_id="BIKE-07"), auth)) == (401, "UNAUTHORIZED")
    assert code(client.delete("/api/v1/nodes/BIKE-07/key", headers=ADMIN_AUTH)) == (
        404, "NODE_NOT_FOUND")


def test_registration_needs_the_operator_and_a_free_name(client):
    for headers in ({}, AUTH):
        assert code(register(client, headers=headers)) == (401, "UNAUTHORIZED")
    register(client)
    assert code(register(client)) == (409, "NODE_EXISTS")
    assert code(register(client, "NODE-01")) == (409, "NODE_EXISTS")  # set in the environment
    assert code(register(client, "bad name")) == (422, "INVALID_PAYLOAD")


def test_only_a_fingerprint_of_the_key_is_stored(client, database, clock):
    key = register(client).json()["key"]
    assert len(key) >= 32
    if database.startswith("postgresql"):
        import psycopg
        with psycopg.connect(database) as db:
            rows = db.execute("SELECT node_id, key_hash FROM node_keys").fetchall()
    else:
        import sqlite3
        with sqlite3.connect(database) as db:
            rows = db.execute("SELECT node_id, key_hash FROM node_keys").fetchall()
    assert rows[0][0] == "BIKE-07" and key not in rows[0][1]


# --- Operator actions --------------------------------------------------------

def change(client, state, event_id=ID, headers=ADMIN_AUTH):
    return client.patch(
        f"/api/v1/events/{event_id}/status", json={"state": state}, headers=headers)


@pytest.mark.parametrize("state", ["CLEARED", "RETRACTED"])
def test_operator_can_close_an_event_and_it_stays_closed(client, clock, state):
    send(client, event2())
    clock.now += 5
    assert change(client, state).json()["event"]["state"] == state
    assert nearby(client)["events"] == []
    assert code(send(client, event2(at=5))) == (409, "EVENT_CLOSED")
    assert code(change(client, "CLEARED")) == (409, "EVENT_CLOSED")
    detail = client.get(f"/api/v1/events/{ID}", headers=ADMIN_AUTH).json()["event"]
    assert [(s["state"], s["source"]) for s in detail["history"]] == [
        ("CONFIRMED", "NODE"), (state, "OPERATOR")]


def test_operator_actions_are_protected(client):
    send(client, event2())
    for headers in ({}, AUTH):
        assert change(client, "CLEARED", headers=headers).status_code == 401
        assert client.get(f"/api/v1/events/{ID}", headers=headers).status_code == 401
    assert change(client, "CONFIRMED").status_code == 422  # only closing is allowed
    assert code(change(client, "CLEARED", new_id())) == (404, "EVENT_NOT_FOUND")
    assert code(client.get("/api/v1/events/none", headers=ADMIN_AUTH)) == (404, "EVENT_NOT_FOUND")


# --- Reports of the same hazard ----------------------------------------------

def test_reports_from_two_nodes_become_one_warning(client, clock):
    send(client, event2(confidence=0.5))
    clock.now += 50
    second = event2(at=50, ttl=600, event_id=new_id(), node_id="NODE-02",
                    latitude=22.57015, confidence=0.9)  # 17 m away
    send(client, second, OTHER_AUTH)
    [found] = nearby(client)["events"]
    assert found["event_id"] == ID  # stays the same, so riders are not told twice
    assert (found["reports"], found["confidence"]) == (2, 0.9)
    clock.now += 11
    [found] = nearby(client)["events"]  # the first report has expired
    assert (found["event_id"], found["reports"]) == (second["event_id"], 1)


@pytest.mark.parametrize("changes", [
    {"latitude": 22.5710},                       # 111 m away
    {"road_direction_deg": 90},                  # other traffic
    {"event_type": "visibility_degradation", "visibility_class": "SEVERE"},
])
def test_different_hazards_stay_separate(client, changes):
    send(client, event2())
    send(client, event2(event_id=new_id(), node_id="NODE-02") | changes, OTHER_AUTH)
    assert len(nearby(client)["events"]) == 2


def test_two_vehicles_seen_by_one_node_stay_separate(client):
    send(client, event2())
    send(client, event2(event_id=new_id()))
    assert len(nearby(client)["events"]) == 2


# --- Privacy and position ----------------------------------------------------

def test_motorcycle_events_lose_their_link_to_the_node_after_a_day(client, clock):
    send(client, event2(source_type="mobile_camera", camera_id="phone-1"))
    send(client, event2(event_id=new_id(), node_id="NODE-02"), OTHER_AUTH)
    clock.now += DAY - 1
    assert {e["node_id"] for e in listed(client)} == {"NODE-01", "NODE-02"}
    clock.now += 2
    stored = {e["source_type"]: e for e in listed(client)}
    assert (stored["mobile_camera"]["node_id"], stored["mobile_camera"]["camera_id"]) == (
        None, None)
    assert stored["roadside_camera"]["node_id"] == "NODE-02"


def test_uncertain_hazard_position_is_allowed_for(client):
    """The rider seems 20 m past it, but its position is only known to 30 m."""
    rider = {"latitude": 22.56982, "accuracy_m": 5}
    send(client, event2())
    assert nearby(client, **rider)["events"] == []
    send(client, event2(event_id=new_id(), location_quality="ESTIMATED",
                        location_accuracy_m=30))
    [found] = nearby(client, **rider)["events"]
    assert found["match_reasons"] == ["WITHIN_GPS_ERROR"]


# --- Health and restarts -----------------------------------------------------

def test_live_and_ready(client):
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}
    ready = client.get("/api/v1/health/ready")
    assert (ready.status_code, ready.json()["status"]) == (200, "ok")


def test_everything_survives_a_backend_restart(database, clock):
    settings = Settings({"NODE-01": KEY}, ADMIN, database)
    with TestClient(create_app(settings, clock)) as first:
        send(first, event2(ttl=600))
        key = register(first).json()["key"]
        first.post("/api/v1/nodes/heartbeat", json=heartbeat(), headers=AUTH)
        before = listed(first)
    clock.now += 5
    with TestClient(create_app(settings, clock)) as second:
        assert listed(second) == before
        assert nearby(second)["events"][0]["alert"] and nearby(second)["coverage"] == "ACTIVE"
        assert send(second, event2(ttl=600)).json()["result"] == "duplicate"
        auth = {"Authorization": f"Bearer {key}"}
        answer = send(second, event2(event_id=new_id(), node_id="BIKE-07"), auth)
        assert answer.status_code == 201


def test_old_format_events_keep_their_age_limit(client):
    assert code(send(client, event(at=-200, ttl=400))) == (410, "EVENT_TOO_OLD")


# --- Found in review ---------------------------------------------------------

def test_a_certain_and_an_uncertain_report_do_not_add_up_to_an_alert(client):
    """Neither report alone may alert: one is unconfirmed, the other too weak."""
    send(client, event2(validation_state="CANDIDATE", confidence=0.9))
    send(client, event2(event_id=new_id(), node_id="NODE-02", confidence=0.3), OTHER_AUTH)
    [found] = nearby(client)["events"]
    assert (found["reports"], found["alert"]) == (2, False)


@pytest.mark.parametrize("changes", [
    {"detector_version": "a\0b"}, {"object_label": "a\0b"},
    {"evidence": {"note": "a\0b"}}, {"evidence": {"a\0b": 1}},
])
def test_text_the_database_cannot_hold_is_refused_for_good(client, changes):
    """A 503 would make the node send it again for ever."""
    assert code(send(client, event2(**changes))) == (422, "INVALID_PAYLOAD")


def test_size_limit_covers_status_changes(client):
    answer = client.patch(f"/api/v1/events/{ID}/status", content=b"x" * 20_000,
                          headers={"Content-Type": "application/json"})
    assert code(answer) == (413, "PAYLOAD_TOO_LARGE")
