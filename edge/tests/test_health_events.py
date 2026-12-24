import json
from datetime import datetime, timedelta, timezone

import pytest

from avyukt_backend.schemas import EventIn
from avyukt_edge.camera import CameraState
from avyukt_edge.health_events import HealthReporter, camera_fault

START = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
FIXED = {"node_id": "N", "camera_id": "c", "latitude": 22.5, "longitude": 88.3}
MOBILE = {"node_id": "B", "camera_id": "c", "simulated": True}


def play(states, node=FIXED, component="camera"):
    """One state per second."""
    sent = []
    reporter = HealthReporter(node, sent.append)
    for second, state in enumerate(states):
        reporter.update(component, state, START + timedelta(seconds=second))
    for event in sent:
        EventIn.model_validate(json.loads(json.dumps(event)))
    return sent


def test_failure_and_recovery_make_one_event_each():
    fault, recovery = play([None] * 5 + ["CAMERA_FROZEN"] * 60 + [None] * 30)
    assert (fault["event_type"], fault["health_state"], fault["validation_state"]) == (
        "camera_health", "CAMERA_FROZEN", "CONFIRMED")
    assert recovery["validation_state"] == "CLEARED"
    assert recovery["event_id"] == fault["event_id"]
    assert recovery["evidence"] == {"lasted_s": 60}


def test_short_interruptions_are_not_reported():
    assert play([None, "CAMERA_DISCONNECTED", "CAMERA_DISCONNECTED", None] * 10) == []


def test_flickering_recovery_does_not_close_the_event():
    assert len(play(["CAMERA_FROZEN"] * 10 + [None, None, "CAMERA_FROZEN"] * 10)) == 1


def test_different_fault_replaces_the_first():
    events = play(["CAMERA_FROZEN"] * 10 + ["CAMERA_DISCONNECTED"] * 10)
    assert [(e["health_state"], e["validation_state"]) for e in events] == [
        ("CAMERA_FROZEN", "CONFIRMED"), ("CAMERA_FROZEN", "CLEARED"),
        ("CAMERA_DISCONNECTED", "CONFIRMED")]


def test_motorcycle_health_events_have_no_position():
    [event] = play(["NETWORK_UNREACHABLE"] * 10, MOBILE, "network")
    assert event["event_type"] == "node_health"
    assert (event["latitude"], event["location_quality"]) == (None, "UNKNOWN")


@pytest.mark.parametrize("state, fault", [
    (CameraState.ONLINE, None), (CameraState.UNKNOWN, None),
    (CameraState.DEGRADED, None),  # still usable; fog alone can cause it
    (CameraState.FROZEN, "CAMERA_FROZEN"), (CameraState.DISCONNECTED, "CAMERA_DISCONNECTED"),
])
def test_which_camera_states_count_as_faults(state, fault):
    assert camera_fault(state) == fault


def test_a_long_fault_is_renewed_so_that_it_does_not_expire():
    events = play(["CAMERA_FROZEN"] * 1500)
    assert len({e["event_id"] for e in events}) == 1
    ends = [datetime.fromisoformat(e["expires_at"]) for e in events]
    starts = [datetime.fromisoformat(e["observed_at"]) for e in events]
    assert all(start < end for start, end in zip(starts[1:], ends, strict=False))
    assert len(events) == 5  # every five minutes, not more


@pytest.mark.parametrize("state, fault", [
    ("OK", None), ("NOT_CONFIGURED", None), ("NO_SPEED", None),
    ("MISSING", "LOCATION_UNAVAILABLE"), ("STALE", "LOCATION_UNAVAILABLE"),
    ("INVALID", "LOCATION_UNAVAILABLE"), ("JUMPED", "LOCATION_UNAVAILABLE"),
])
def test_which_location_states_count_as_faults(state, fault):
    from avyukt_edge.health_events import location_fault
    assert location_fault(state) == fault
