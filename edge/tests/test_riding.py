"""What changes when the camera rides on a motorcycle: mounting, curves, slow riding, sensors."""

import json

import numpy as np
import pytest

import test_mobile
from avyukt_backend.schemas import EventIn
from avyukt_edge.location import Fix, parse_fix
from avyukt_edge.motion import CameraGeometry, Judge, Motion
from avyukt_edge.node import NodeConfig
from avyukt_edge.telemetry import Telemetry
from road_sim import CAMERA_HEIGHT, FOCAL, HFOV_DEG, HORIZON, H, Road, Thing, W

GPS = {"latitude": 22.5, "longitude": 88.3, "accuracy_m": 5}


class Curve(test_mobile.Ride):
    """Straight pictures, but the GPS reports a curve."""

    degrees_per_s = 0.0
    lean = None

    def read(self, now, clock):
        fix = super().read(now, clock)
        return Fix(fix.latitude, fix.longitude, 5, fix.speed_mps,
                   (350 + self.degrees_per_s * int(self.t)) % 360)  # once a second

    def lean_deg(self, clock):
        return self.lean


def test_nothing_is_confirmed_in_a_curve_because_straight_ahead_is_not_the_path():
    straight, curve = Curve(Road(14, [Thing(60)])), Curve(Road(14, [Thing(60)]))
    curve.degrees_per_s = 12
    assert len(straight(4.5)) == 1
    assert curve(3.5) == []
    assert {s.reason for _, s in curve.pipeline.sightings} == {"TURNING"}
    assert curve(1) == []


def test_a_leaning_phone_has_the_same_effect_and_upright_has_none():
    leaning, upright = Curve(Road(14, [Thing(60)])), Curve(Road(14, [Thing(60)]))
    leaning.lean, upright.lean = -20.0, 2.0
    assert leaning(4.5) == []
    assert len(upright(4.5)) == 1


def test_normal_gps_noise_is_not_a_curve():
    noise = np.random.default_rng(3).normal(0, 2, 50)
    for start in range(0, 40, 10):
        quiet = Curve(Road(14, [Thing(60)], seed=start))
        quiet.read = lambda now, clock, r=quiet, s=start: Fix(
            22.5 + r.road.travelled(r.t) / 111_195, 88.3, 5, 14, (noise[s + int(r.t)]) % 360)
        assert len(quiet(4.5)) == 1


@pytest.mark.parametrize("measured, state", [
    (True, "CONFIRMED"), (None, "CONFIRMED"), (False, "CANDIDATE")])
def test_an_unmeasured_camera_never_confirms_a_hazard(monkeypatch, measured, state):
    config = NodeConfig(
        "BIKE-01", None, None, "http://x", mode="mobile", camera_measured=measured,
        camera={"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON})
    monkeypatch.setattr(test_mobile, "CONFIG", config)
    events = test_mobile.Ride(Road(14, [Thing(60)]))(4.5)
    events += test_mobile.Ride(Road(14, fog=0.06))(12)
    assert {e["event_type"] for e in events} == {
        "stationary_obstruction", "visibility_degradation"}
    assert {e["validation_state"] for e in events} == {state}
    for event in events:
        EventIn.model_validate(event)
        assert event["evidence"].get("camera_measured", True) is (measured is not False)


def test_measured_is_for_a_moving_camera_and_must_be_a_truth_value():
    for bad in ({"camera_measured": "yes"}, {"mode": "roadside", "camera_measured": True}):
        with pytest.raises(ValueError):
            NodeConfig(**{"node_id": "B", "latitude": 1, "longitude": 1, "mode": "mobile",
                          "backend_url": "http://x"} | bad)


@pytest.mark.parametrize("yaw, offset", [(5, 0), (-4, 0.3), (0, -0.3)])
def test_a_camera_mounted_sideways_or_off_centre_is_corrected(yaw, offset):
    """An object straight ahead of the bike, drawn where such a camera would see it."""
    judge = Judge(CameraGeometry(HFOV_DEG, CAMERA_HEIGHT, HORIZON, yaw, offset))

    class Track:
        id, label = 1, "car"

    for k in range(8):
        z = 36 - 2.8 * k
        middle = W / 2 + FOCAL * np.tan(np.arctan(-offset / z) - np.radians(yaw))
        half, tall, foot = FOCAL * 0.9 / z, FOCAL * 1.55 / z, HORIZON * H + FOCAL * 1.2 / z
        Track.box, Track.last_seen = (middle - half, foot - tall, middle + half, foot), k / 5
        result = judge.update(Track, 2.8 * k, (W, H))
    assert result.motion is Motion.STATIONARY and abs(result.across_m) < 0.2 and result.in_path


@pytest.mark.parametrize("bad", [{"yaw_deg": 30}, {"offset_m": 2}])
def test_impossible_mounting_is_refused(bad):
    with pytest.raises(ValueError):
        CameraGeometry(**bad)


@pytest.mark.parametrize("speed, kept", [(None, False), (0.0, False), (2.4, False), (2.5, True)])
def test_gps_heading_is_ignored_when_slow(speed, kept):
    fix = parse_fix(GPS | {"speed_mps": speed, "heading_deg": 90})
    assert (fix.heading_deg == 90) is kept and fix.latitude == 22.5


def telemetry(tmp_path, *rows, **options):
    path = tmp_path / "ride.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows))
    return Telemetry(path, **options)


def test_telemetry_gives_each_frame_the_newest_value_from_before_it(tmp_path):
    source = telemetry(
        tmp_path, {"kind": "orientation", "t": 100.0, "roll_deg": 1},
        {"kind": "gps", "t": 101.0, **GPS, "speed_mps": 10, "heading_deg": 20},
        {"kind": "orientation", "t": 101.1, "roll_deg": 9},
        {"kind": "gps", "t": 102.0, **GPS, "speed_mps": 12, "heading_deg": 30}, video_starts_at=100)
    assert source.read(None, 0.0) is None and source.problem == "MISSING"
    assert source.lean_deg(0.05) == 1
    assert source.read(None, 1.9).speed_mps == 10  # not the later one
    assert source.lean_deg(1.15) == 9
    assert source.lean_deg(1.9) is None  # too old
    assert source.read(None, 2.1).heading_deg == 30
    assert source.read(None, 5.0) is None


@pytest.mark.parametrize("row", [
    {"kind": "gps", "t": 1, "latitude": 95, "longitude": 1, "accuracy_m": 5},
    {"kind": "accel", "t": 1, "x": 0, "y": "a", "z": 9}, {"kind": "gyro", "t": 1, "x": 0, "y": 0},
    {"kind": "smell", "t": 1}, {"kind": "orientation", "roll_deg": 1},
    {"kind": "orientation", "t": 1, "roll_deg": 400}, {"kind": "accel", "t": 1, "x": 500,
                                                       "y": 0, "z": 0},
])
def test_bad_telemetry_rows_are_counted_and_left_out(tmp_path, row):
    source = telemetry(tmp_path, row, {"kind": "accel", "t": 0, "x": 0, "y": 0, "z": 9.8})
    assert source.summary()["rejected"] == 1
    assert source.summary()["counts"] == {"accel": 1}


def test_vibration_is_measured_from_the_accelerometer(tmp_path):
    rows = [{"kind": "accel", "t": k / 100, "x": 0, "y": 0, "z": 9.8 + 2 * (-1) ** k}
            for k in range(200)]
    assert telemetry(tmp_path, *rows).summary()["vibration_rms_mps2"] == pytest.approx(2, abs=0.05)
    assert telemetry(tmp_path, rows[0]).summary()["vibration_rms_mps2"] is None


def test_the_four_decisions_are_told_apart():
    run = Curve(Road(14, [Thing(60)]))
    seen = []
    for _ in range(22):
        run(0.2)
        seen += [run.pipeline.decision(t, s) for t, s in run.pipeline.sightings]
    order = list(dict.fromkeys(seen))
    assert order[0] == "UNCERTAIN" and order[-1] == "CONFIRMED_OBSTRUCTION"
    assert "STATIONARY_CANDIDATE" in order
    moving = Curve(Road(14, [Thing(25, 14)]))
    moving(4)
    assert {moving.pipeline.decision(t, s) for t, s in moving.pipeline.sightings} == {"MOVING"}
