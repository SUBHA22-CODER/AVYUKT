"""The whole motorcycle pipeline on drawn frames, with boxes from the simulator."""

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from avyukt_backend.schemas import EventIn
from avyukt_edge.camera import CameraState, Frame, HealthSnapshot
from avyukt_edge.detection import Detection
from avyukt_edge.location import Fix
from avyukt_edge.mobile import MobilePipeline
from avyukt_edge.node import NodeConfig
from road_sim import CAMERA_HEIGHT, HFOV_DEG, HORIZON, Road, Thing

START = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
CONFIG = NodeConfig(
    "BIKE-01", None, None, "http://x", mode="mobile", camera_id="phone-1", simulated=True,
    camera={"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON})
OK = HealthSnapshot(CameraState.ONLINE, (), 0, 5, 0, 0, 0, 0, 0)
BROKEN = HealthSnapshot(CameraState.FROZEN, ("UNCHANGED_FRAMES",), 0, 5, 0, 0, 0, 0, 0)
METRE = 1 / 111_195


class Ride:
    """The bike rides north from (22.5, 88.3)."""

    def __init__(self, road, noise_px=1.0, seed=0, fps=5, start=START):
        self.road, self.fps, self.start = road, fps, start
        self.rng, self.noise = np.random.default_rng(seed), noise_px
        self.sent, self.t, self.connection = [], 0.0, 1
        self.gps = True
        self.pipeline = MobilePipeline(CONFIG, self.sent.append, self, self)

    version = "sim"

    def detect(self, image):
        return [Detection(q.label, 0.8, tuple(np.array(b) + self.rng.normal(0, self.noise, 4)))
                for q in self.road.things if (b := self.road.box(q, self.t))]

    def read(self, now, clock):
        if not self.gps:
            return None
        return Fix(22.5 + self.road.travelled(self.t) * METRE, 88.3, 5, self.road.speed, 0.0)

    def restart(self):
        pass

    def __call__(self, seconds, health=OK):
        for _ in range(int(seconds * self.fps)):
            frame = Frame(self.road.frame(self.t), 0, self.t,
                          self.start + timedelta(seconds=self.t), self.connection)
            self.pipeline.process(frame, health)
            self.t += 1 / self.fps
        return self.sent


def test_stopped_car_makes_one_event_near_its_true_position():
    [event] = Ride(Road(14, [Thing(60)], shake_deg=0.5))(4.5)
    EventIn.model_validate(json.loads(json.dumps(event)))
    assert (event["event_type"], event["validation_state"]) == (
        "stationary_obstruction", "CONFIRMED")
    assert event["source_type"] == "mobile_camera"
    assert event["location_quality"] == "ESTIMATED"
    error_m = abs(event["latitude"] - (22.5 + 60 * METRE)) / METRE
    assert error_m < event["location_accuracy_m"] < 25
    assert event["road_direction_deg"] == 0
    assert (event["severity"], event["simulated"]) == ("HIGH", True)


def test_event_outlives_the_ride_past():
    [event] = Ride(Road(14, [Thing(60)]))(4.5)
    life = datetime.fromisoformat(event["expires_at"]) - datetime.fromisoformat(
        event["observed_at"])
    assert life == timedelta(minutes=10)


@pytest.mark.parametrize("things", [
    [Thing(25, 14)], [Thing(70, -10, across=-3.5)], [Thing(60, across=5)], [],
])
def test_normal_traffic_and_parked_cars_make_no_event(things):
    """Keeping pace, oncoming in the other lane, parked off the road, empty road."""
    for seed in range(3):
        assert Ride(Road(14, things, shake_deg=0.5, seed=seed), seed=seed)(5) == []


def test_without_gps_no_obstruction_is_claimed():
    ride = Ride(Road(14, [Thing(60)]))
    ride.gps = False
    assert ride(4.5) == []


def test_waiting_in_traffic_makes_no_event():
    assert Ride(Road(0, [Thing(8), Thing(16, across=3)]))(8) == []


def test_line_of_stopped_vehicles_is_only_a_candidate():
    things = [Thing(55), Thing(56, across=-3), Thing(57, across=3)]
    states = {e["validation_state"] for e in Ride(Road(14, things))(4)}
    assert states <= {"CANDIDATE"}


def test_fog_event_covers_everyone_and_uses_the_bike_position():
    [event] = Ride(Road(14, fog=0.06), fps=2)(14)
    EventIn.model_validate(json.loads(json.dumps(event)))
    assert (event["event_type"], event["visibility_class"]) == (
        "visibility_degradation", "SEVERE")
    assert event["affects_all_directions"] and event["location_quality"] == "NODE_POSITION"


def test_fog_without_gps_is_reported_without_a_position():
    ride = Ride(Road(14, fog=0.06), fps=2)
    ride.gps = False
    [event] = ride(14)
    EventIn.model_validate(json.loads(json.dumps(event)))
    assert (event["latitude"], event["location_quality"]) == (None, "UNKNOWN")


def test_broken_camera_makes_no_events_and_shows_no_old_result():
    ride = Ride(Road(14, [Thing(60)], fog=0.06))
    assert ride(4, BROKEN) == []
    assert ride.pipeline.visibility.reason == "CAMERA_FROZEN"


def test_evidence_explains_the_decision_without_the_riders_speed():
    [event] = Ride(Road(14, [Thing(60)]))(4.5)
    assert {"closing", "error", "range_m", "samples"} <= set(event["evidence"])
    assert not any("speed" in name for name in event["evidence"])


def test_bad_camera_geometry_is_refused():
    with pytest.raises((ValueError, TypeError)):
        NodeConfig("B", None, None, "http://x", mode="mobile", camera={"horizon": 2})
    with pytest.raises(ValueError, match="moving camera"):
        NodeConfig("B", 1, 1, "http://x", camera={"horizon": 0.4})


def ride_with_scores(scores):
    ride, count = Ride(Road(14, [Thing(60)])), iter(range(1000))
    plain = Ride.detect
    ride.detect = lambda image: [
        Detection(d.label, scores[next(count) % len(scores)], d.box) for d in plain(ride, image)]
    return ride(4.5)


def test_weak_detections_that_hold_a_track_do_not_lower_its_confidence():
    [event] = ride_with_scores([0.7, 0.15, 0.15])
    assert event["confidence"] == pytest.approx(0.7)


def test_confirmed_events_are_always_strong_enough_to_warn_riders():
    """Otherwise a "confirmed" event would silently never reach anyone."""
    from avyukt_backend.matching import MatchingConfig
    from avyukt_edge.mobile import MobileConfig
    assert MobileConfig().min_confidence >= MatchingConfig().min_alert_confidence
    [weak] = ride_with_scores([0.37])
    [strong] = ride_with_scores([0.45])
    assert (weak["validation_state"], strong["validation_state"]) == ("CANDIDATE", "CONFIRMED")


def test_same_vehicle_followed_again_after_a_loss_is_not_reported_twice():
    ride = Ride(Road(14, [Thing(60)]))
    ride(2.6)
    first = len(ride.sent)
    ride.pipeline._tracker.reset()  # as after a short camera interruption
    ride(1.6)
    assert (first, len(ride.sent)) == (1, 1)


# --- GPS lost and found again ------------------------------------------------

def test_vehicle_is_found_after_the_gps_returns():
    ride = Ride(Road(14, [Thing(150)]))
    ride(2)
    ride.gps = False
    assert ride(3) == [] and ride.pipeline.location_state == "MISSING"
    ride.gps = True
    [event] = ride(5.7)
    assert ride.pipeline.location_state == "OK"
    assert event["location_quality"] == "ESTIMATED"
    assert (event["latitude"] - 22.5) / METRE == pytest.approx(150, abs=25)


def test_fog_first_seen_without_gps_is_placed_once_the_gps_returns():
    """An event without a position warns nobody."""
    ride = Ride(Road(14, fog=0.06), fps=2)
    ride.gps = False
    ride(10)
    ride.gps = True
    lost, placed = ride(6)
    assert (lost["location_quality"], placed["location_quality"]) == ("UNKNOWN", "NODE_POSITION")


def test_location_state_covers_every_case():
    ride = Ride(Road(14))
    assert ride.pipeline.location_state == "UNKNOWN"  # nothing read yet
    ride(0.4)
    assert ride.pipeline.location_state == "OK"
    ride.problem, ride.gps = "STALE", False
    ride(0.4)
    assert ride.pipeline.location_state == "STALE"
    ride(0.4, BROKEN)
    assert ride.pipeline.location_state == "UNKNOWN"
    assert MobilePipeline(CONFIG, print).location_state == "NOT_CONFIGURED"


def test_restarted_odometer_does_not_mix_with_older_distances():
    from avyukt_edge.motion import CameraGeometry, Judge, Motion
    from avyukt_edge.tracking import Track
    judge = Judge(CameraGeometry(HFOV_DEG, CAMERA_HEIGHT, HORIZON))
    road = Road(14, [Thing(45)])
    for step, travelled in enumerate((20, 22.8, 25.6, 28.4, 0, 2.8)):
        if step == 4:
            judge.forget_distances()
        track = Track(1, road.box(road.things[0], step / 5), 0.8, 0, step / 5)
        track.labels["car"] = 1
        sighting = judge.update(track, travelled, (640, 360))
    assert (sighting.motion, sighting.samples) == (Motion.UNKNOWN, 2)
