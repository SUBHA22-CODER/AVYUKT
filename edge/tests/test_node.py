import json
import threading
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from avyukt_edge.camera import CameraState, Frame, HealthSnapshot
from avyukt_edge.detection import Detection
from avyukt_edge.events import EventLedger
from avyukt_edge.node import NodeConfig, Pipeline
from avyukt_edge.publisher import Publisher
from avyukt_edge.sensors import SensorFile
from avyukt_edge.visibility import VisibilityReference
from test_visibility import shot

START = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
CONFIG = NodeConfig(
    "N", 22.5, 88.3, "http://x", road_direction_deg=180,
    lane_polygon=[[0, 0], [1, 0], [1, 1], [0, 1]],
)


def health(state=CameraState.ONLINE, *reasons):
    return HealthSnapshot(state, reasons, 0, 5, 0, 0, 0, 0, 0)


class FakeDetector:
    version = "fake"
    found = [Detection("car", 0.9, (100, 60, 180, 120))]

    def detect(self, image):
        return self.found


class Play:
    def __init__(self):
        self.sent = []
        reference = VisibilityReference.from_images([shot() for _ in range(10)])
        self.detector = FakeDetector()
        self.pipeline = Pipeline(CONFIG, self.sent.append, self.detector, reference)
        self.now, self.connection = 0.0, 1

    def __call__(self, seconds, light=lambda: 1.0, state=None):
        first = len(self.sent)
        for _ in range(int(seconds * 5)):
            self.now += 0.2
            frame = Frame(shot(light()), 0, self.now,
                          START + timedelta(seconds=self.now), self.connection)
            self.pipeline.process(frame, state or health())
        return [(e["event_type"], e["validation_state"]) for e in self.sent[first:]]


OBSTRUCTION, FOG = "stationary_obstruction", "visibility_degradation"


def test_obstruction_events_are_renewed_and_cleared():
    play = Play()
    assert play(20) == [(OBSTRUCTION, "CANDIDATE"), (OBSTRUCTION, "CONFIRMED")]
    assert play(20) == [(OBSTRUCTION, "CONFIRMED")]  # renewal
    play.detector.found = []
    assert play(8) == [(OBSTRUCTION, "CLEARED")]
    assert len({e["event_id"] for e in play.sent}) == 1
    assert play.sent[0]["road_direction_deg"] == 180


def test_camera_fault_stops_events_without_clearing():
    play = Play()
    play(20)
    assert play(100, state=health(CameraState.FROZEN, "UNCHANGED_FRAMES")) == []
    assert play.pipeline.visibility.reason == "CAMERA_FROZEN"
    # The old event has expired by now, so this is a new one.
    play(20)
    assert len({e["event_id"] for e in play.sent}) == 2


def test_short_reconnect_continues_the_same_event():
    play = Play()
    play(20)
    play.connection = 2
    play(20)
    assert len({e["event_id"] for e in play.sent}) == 1
    assert all(e["validation_state"] != "CLEARED" for e in play.sent)


def test_fog_event_covers_all_directions():
    play = Play()
    play.detector.found = []
    play(10)
    assert play(20, lambda: 0.45) == [(FOG, "CONFIRMED")]
    event = play.sent[-1]
    assert event["visibility_class"] == "REDUCED"
    assert event["affects_all_directions"] and event["road_direction_deg"] is None
    assert play(15) == [(FOG, "CLEARED")]


def test_events_match_the_backend_contract():
    from avyukt_backend.schemas import EventIn
    play = Play()
    play(20)
    play(20, lambda: 0.45)
    assert {e["event_type"] for e in play.sent} == {OBSTRUCTION, FOG}
    for event in play.sent:
        EventIn.model_validate(json.loads(json.dumps(event)))


def test_ledger_gives_a_new_id_after_expiry():
    sent = []
    node = {"node_id": "N", "latitude": 0, "longitude": 0, "road_direction_deg": None}
    ledger = EventLedger(node, sent.append)
    for seconds in (0, 10, 16, 80):
        ledger.observe("k", OBSTRUCTION, "CONFIRMED", 0.5, START + timedelta(seconds=seconds), "v")
    assert len(sent) == 3
    assert sent[0]["event_id"] == sent[1]["event_id"] != sent[2]["event_id"]


def pending_event(event_id="A", ttl=60, **extra):
    expires = datetime.now(timezone.utc) + timedelta(seconds=ttl)
    return {"event_id": event_id, "expires_at": expires.isoformat()} | extra


def wait_for(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.01)


def run_publisher(transport, action, **options):
    publisher = Publisher(transport, dict, backoff_s=0.02, max_backoff_s=0.05, **options)
    publisher.start()
    try:
        action(publisher)
    finally:
        publisher.stop()
    return publisher


def test_publisher_buffers_newest_versions_and_recovers():
    online, received = threading.Event(), []

    def transport(path, payload):
        if not online.is_set():
            raise OSError("offline")
        if "event_id" in payload:
            received.append((payload["event_id"], payload.get("v")))
        return 200

    def action(publisher):
        for item in (pending_event("A", v=1), pending_event("A", v=2),
                     pending_event("old", ttl=-1), pending_event("B", v=1)):
            publisher.publish(item)
        wait_for(lambda: publisher.failures >= 2)
        assert publisher.pending >= 2
        online.set()
        wait_for(lambda: publisher.pending == 0)

    publisher = run_publisher(transport, action)
    assert received == [("A", 2), ("B", 1)]
    assert publisher.discarded == 1


def test_publisher_backlog_is_bounded():
    def offline(path, payload):
        raise OSError("offline")

    publisher = Publisher(offline, dict, max_pending=3)
    for index in range(10):
        publisher.publish(pending_event(str(index)))
    assert (publisher.pending, publisher.discarded) == (3, 7)


@pytest.mark.parametrize("status, rejected", [(409, 1), (422, 1), (201, 0)])
def test_refused_events_are_not_retried(status, rejected):
    def action(publisher):
        publisher.publish(pending_event())
        wait_for(lambda: publisher.pending == 0)

    assert run_publisher(lambda p, b: status, action).rejected == rejected


@pytest.mark.parametrize("change, status", [
    ({}, "OK"), ({"pressure_hpa": 20}, "IMPLAUSIBLE"),
    ({"timestamp": "2026-12-22T11:00:00+00:00"}, "STALE"),
    ({"temperature_c": "warm"}, "UNAVAILABLE"), ({"timestamp": "2026-12-22T12:00:00"}, "UNAVAILABLE"),
])
def test_sensor_readings_are_validated(tmp_path, change, status):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({
        "sensor_id": "BMP280-01", "temperature_c": 27.4, "pressure_hpa": 1007.8,
        "timestamp": START.isoformat()} | change))
    reading = SensorFile(path).read(START)
    assert reading["status"] == status
    assert (reading["temperature_c"] is not None) == (status == "OK")


def test_missing_sensor_does_not_raise(tmp_path):
    assert SensorFile(tmp_path / "none.json").read()["status"] == "UNAVAILABLE"


@pytest.mark.parametrize("bad", [
    {"latitude": 95}, {"road_direction_deg": 360}, {"lane_polygon": [[0, 0], [1, 1]]},
    {"lane_polygon": [[0, 0], [5, 0], [1, 1]]}, {"unknown": 1},
])
def test_bad_node_config_is_refused(tmp_path, bad):
    data = {"node_id": "N", "latitude": 1, "longitude": 1, "backend_url": "http://x"}
    path = tmp_path / "node.json"
    path.write_text(json.dumps(data))
    assert NodeConfig.load(path).node_id == "N"
    path.write_text(json.dumps(data | bad))
    with pytest.raises((ValueError, TypeError)):
        NodeConfig.load(path)
