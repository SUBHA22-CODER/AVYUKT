"""What the rider map and the operations dashboard need from the API, on both databases."""

import uuid

import pytest
from test_api import (  # noqa: F401  (client and clock are fixtures)
    ADMIN_AUTH, AUTH, KEY, OTHER, client, clock, code, heartbeat, nearby, send,
)
from test_schema_v2 import event2


def new_id():
    return str(uuid.uuid4())


# --- Rider map ---------------------------------------------------------------

def test_nearby_says_where_the_hazard_is_from_the_rider(client):
    send(client, event2(location_accuracy_m=23))
    [found] = nearby(client)["events"]  # the rider is north of it, going south
    assert (found["bearing_deg"], found["location_accuracy_m"]) == (180, 23)
    assert (found["affects_all_directions"], found["road_direction_deg"]) == (False, 180)
    [found] = nearby(client, latitude=22.57, longitude=88.355, heading_deg=None)["events"]
    assert found["bearing_deg"] == 90


def test_nearby_never_repeats_a_position(client):
    """Neither the rider's, nor the hazard's, which would tell where a motorcycle was."""
    send(client, event2())
    answer = nearby(client)
    assert answer["events"]
    text = str(answer)
    assert "latitude" not in text and "longitude" not in text and "node_id" not in text


# --- Dashboard: nodes --------------------------------------------------------

def nodes(client):
    return client.get("/api/v1/nodes", headers=ADMIN_AUTH).json()


def test_registered_nodes_that_never_reported_are_listed(client):
    client.post("/api/v1/nodes/register", json={"node_id": "BIKE-7"}, headers=ADMIN_AUTH)
    client.post("/api/v1/nodes/heartbeat", json=heartbeat(), headers=AUTH)
    answer = nodes(client)
    assert answer["never_reported"] == ["BIKE-7", "NODE-02"]
    assert [(n["node_id"], n["registered"]) for n in answer["nodes"]] == [("NODE-01", True)]


def test_revoked_node_is_marked(client):
    key = client.post("/api/v1/nodes/register", json={"node_id": "BIKE-7"},
                      headers=ADMIN_AUTH).json()["key"]
    beat = heartbeat(node_id="BIKE-7")
    client.post("/api/v1/nodes/heartbeat", json=beat, headers={"Authorization": f"Bearer {key}"})
    client.delete("/api/v1/nodes/BIKE-7/key", headers=ADMIN_AUTH)
    assert [n["registered"] for n in nodes(client)["nodes"]] == [False]


def test_node_list_contains_no_keys(client):
    key = client.post("/api/v1/nodes/register", json={"node_id": "BIKE-7"},
                      headers=ADMIN_AUTH).json()["key"]
    text = str(nodes(client))
    assert not any(secret in text for secret in (key, KEY, OTHER, "key_hash"))


# --- Dashboard: active and closed --------------------------------------------

def events(client, status):
    return client.get(f"/api/v1/events?status={status}", headers=ADMIN_AUTH)


def test_active_and_closed_events_are_separate(client, clock):
    live, gone, cleared = (event2(event_id=new_id(), ttl=ttl) for ttl in (600, 30, 600))
    for event in (live, gone, cleared):
        send(client, event)
    client.patch(f"/api/v1/events/{cleared['event_id']}/status", json={"state": "CLEARED"},
                 headers=ADMIN_AUTH)
    clock.now += 60
    found = {s: {e["event_id"]: e["state"] for e in events(client, s).json()["events"]}
             for s in ("active", "closed")}
    assert found == {
        "active": {live["event_id"]: "CONFIRMED"},
        "closed": {gone["event_id"]: "EXPIRED", cleared["event_id"]: "CLEARED"}}


def test_many_newer_closed_events_do_not_hide_an_active_one(client, clock):
    active = event2(ttl=600)
    send(client, active)
    for _ in range(105):
        clock.now += 0.6  # stays below the request limit
        send(client, event2(event_id=new_id(), ttl=1))
    clock.now += 5
    assert [e["event_id"] for e in events(client, "active").json()["events"]] == [
        active["event_id"]]
    assert len(events(client, "closed").json()["events"]) == 100


@pytest.mark.parametrize("status", ["", "all", "active'--"])
def test_other_status_values_are_refused(client, status):
    assert code(events(client, status)) == (422, "INVALID_PAYLOAD")
    assert client.get("/api/v1/events?status=active").status_code == 401
