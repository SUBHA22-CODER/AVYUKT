"""Is a vehicle stationary, judged from a moving bike? Simulated input only."""

import numpy as np
import pytest

from avyukt_edge.detection import Detection
from avyukt_edge.motion import (
    CameraGeometry, Judge, Motion, ShakeEstimator, Sighting,
)
from avyukt_edge.tracking import Tracker
from road_sim import CAMERA_HEIGHT, HFOV_DEG, HORIZON, H, Road, Thing, W

GEOMETRY = CameraGeometry(HFOV_DEG, CAMERA_HEIGHT, HORIZON)


def ride(road, fps=5, noise_px=1.0, seed=0, start=0.0, seconds=6, drop=0.0, travelled=None):
    """Judge the first thing on the road at every frame. Boxes are true boxes plus noise."""
    rng, tracker, judge = np.random.default_rng(seed), Tracker(), Judge(GEOMETRY)
    results = []
    for t in np.arange(start, start + seconds, 1 / fps):
        if rng.random() < drop:
            continue
        found = [Detection(q.label, 0.8, tuple(np.array(b) + rng.normal(0, noise_px, 4)))
                 for q in road.things if (b := road.box(q, t))]
        distance = road.travelled(t) if travelled is None else travelled(t)
        tracks = tracker.update(found, t)
        for track in tracks:
            if track.last_seen == t:
                results.append((road.distance(road.things[0], t), track.id,
                                judge.update(track, distance, (W, H))))
    return results


def kinds(results):
    return {r.motion for _, _, r in results}


@pytest.mark.parametrize("speed", [8, 14, 22])
def test_stopped_car_ahead_is_stationary(speed):
    results = ride(Road(speed, [Thing(60)]))
    assert Motion.STATIONARY in kinds(results) and Motion.MOVING not in kinds(results)
    first = next(z for z, _, r in results if r.motion is Motion.STATIONARY)
    assert first > 15


@pytest.mark.parametrize("other", [14, 12, 18, 9, -10])
def test_moving_vehicles_are_never_called_stationary(other):
    """Keeping pace, a little slower, faster, much slower, and oncoming."""
    for seed in range(5):
        assert Motion.STATIONARY not in kinds(
            ride(Road(14, [Thing(35 if other > 0 else 80, other)]), seed=seed))


def test_nothing_is_decided_while_the_bike_stands_or_speed_is_unknown():
    assert kinds(ride(Road(0, [Thing(20)]))) == {Motion.UNKNOWN}
    assert kinds(ride(Road(14, [Thing(60)]), travelled=lambda t: None)) == {Motion.UNKNOWN}


def test_shaking_and_leaning_do_not_cause_false_stationary():
    for seed in range(8):
        road = Road(14, [Thing(25, 14)], shake_deg=1.0, lean_deg=8, seed=seed)
        assert Motion.STATIONARY not in kinds(ride(road, seed=seed, noise_px=2))


def test_dropped_frames_are_tolerated():
    results = ride(Road(14, [Thing(70)]), drop=0.3, seed=3)
    assert Motion.STATIONARY in kinds(results)


def test_box_cut_by_the_picture_edge_is_not_used():
    judge, tracker = Judge(GEOMETRY), Tracker()
    for i in range(8):
        [track] = tracker.update([Detection("car", 0.9, (0, 100, 200, 359))], i * 0.2)
        result = judge.update(track, i * 3.0, (W, H))
    assert result.motion is Motion.UNKNOWN and result.samples == 0


@pytest.mark.parametrize("across, in_path", [(0, True), (1.2, True), (4.5, False), (-5, False)])
def test_position_across_the_road(across, in_path):
    decided = [r for _, _, r in ride(Road(14, [Thing(60, across=across)]))
               if r.motion is Motion.STATIONARY]
    assert decided and all(r.in_path is in_path for r in decided)


def test_range_is_close_to_the_truth():
    for z, _, r in ride(Road(14, [Thing(60)])):
        if r.motion is Motion.STATIONARY:
            assert abs(r.range_m - z) < 0.25 * z


def test_tracker_follows_a_fast_growing_box():
    results = ride(Road(22, [Thing(70)]), fps=5)
    assert len({track for _, track, _ in results}) == 1


def test_tracker_two_passes_keep_a_weakly_seen_object():
    def ids(second_pass):
        tracker, seen = Tracker(second_pass=second_pass, lost_after_s=0.5), set()
        for i in range(20):
            score = 0.8 if i < 5 or i > 14 else 0.2
            for track in tracker.update([Detection("car", score, (100, 100, 160, 150))], i * 0.2):
                seen.add(track.id)
        return len(seen)
    assert ids(True) == 1
    assert ids(False) == 2


def test_weak_detections_never_start_a_track():
    assert Tracker().update([Detection("car", 0.2, (1, 1, 50, 50))], 0) == []


def test_shake_estimator_measures_pitch():
    road = Road(14, shake_deg=0.8, seed=2)
    shake, truth, measured = ShakeEstimator(GEOMETRY), [], []
    for t in np.arange(0, 4, 0.2):
        shake.update(road.frame(t), t)
        measured.append(shake.offset_px)
        truth.append(road.project(t, [[0, 0, 1e6]])[0, 1])
    truth, measured = np.array(truth[5:]), np.array(measured[5:])
    error = (measured - measured.mean()) - (truth - truth.mean())
    assert truth.std() > 5
    assert error.std() < 0.5 * truth.std()


def test_sighting_reports_why_it_is_undecided():
    [track] = Tracker().update([Detection("car", 0.9, (300, 140, 340, 175))], 0)
    result = Judge(GEOMETRY).update(track, 0.0, (W, H))
    assert isinstance(result, Sighting) and result.reason == "FEW_SAMPLES"


# A vehicle's height is not known, and the detector mixes up cars and trucks.
@pytest.mark.parametrize("label, height", [
    ("car", 1.85), ("car", 2.3), ("truck", 1.5), ("truck", 2.2), ("truck", 3.8)])
def test_stopped_vehicle_of_unusual_height_is_found(label, height):
    for seed in range(4):
        road = Road(14, [Thing(60, label=label, height=height)], shake_deg=0.3, seed=seed)
        assert Motion.STATIONARY in kinds(ride(road, seed=seed))


@pytest.mark.parametrize("label, height", [("car", 1.85), ("car", 2.3), ("truck", 3.8)])
def test_tall_oncoming_vehicle_is_rarely_called_stationary(label, height):
    wrong = 0
    for seed in range(20):
        road = Road(14, [Thing(80, -8, label=label, height=height)], shake_deg=0.3, seed=seed)
        wrong += Motion.STATIONARY in kinds(ride(road, seed=seed))
    assert wrong <= 2


def test_measured_shake_is_removed_from_the_road_contact():
    """The same box, once level and once with the horizon known to be 10 px lower."""
    ranges = []
    for shift in (0, 10):
        judge, tracker = Judge(GEOMETRY), Tracker()
        road = Road(14, [Thing(60)])
        for t in np.arange(0, 3, 0.2):
            box = np.array(road.box(road.things[0], t)) + [0, shift, 0, shift]
            [track] = tracker.update([Detection("car", 0.9, tuple(box))], t)
            result = judge.update(track, 14 * t, (W, H), horizon_offset_px=shift)
        ranges.append(result.range_m)
    assert ranges[0] == pytest.approx(ranges[1])


def hidden_ride(road, hide, seed=0):
    """Like ride(), but hide(t, box) may cut the box or return None."""
    rng, tracker, judge, found = np.random.default_rng(seed), Tracker(), Judge(GEOMETRY), set()
    for t in np.arange(0, 5, 0.2):
        box = road.box(road.things[0], t)
        box = hide(t, box) if box else None
        seen = [Detection("car", 0.8, tuple(np.array(box) + rng.normal(0, 1, 4)))] if box else []
        for track in tracker.update(seen, t):
            if track.last_seen == t:
                found.add(judge.update(track, road.travelled(t), (W, H)).motion)
    return found


def test_stopped_car_hidden_for_a_moment_is_still_found():
    found = hidden_ride(Road(14, [Thing(62)]), lambda t, box: None if 1 < t < 2 else box)
    assert Motion.STATIONARY in found


def test_car_keeping_pace_that_slowly_comes_into_view_is_not_stationary():
    """Its box grows because less of it is hidden, not because it gets closer."""
    def lower_part_hidden(t, box):
        x1, y1, x2, y2 = box
        return x1, y1, x2, y1 + (y2 - y1) * min(1, 0.4 + 0.15 * t)
    for seed in range(10):
        found = hidden_ride(Road(14, [Thing(20, 14)]), lower_part_hidden, seed)
        assert Motion.STATIONARY not in found


def test_shaking_steady_vehicle_keeps_its_identity():
    """Prediction must not turn noise in the box into a lost track."""
    extra = 0
    for seed in range(20):
        road = Road(14, [Thing(25, 14)], shake_deg=0.6, lean_deg=6, seed=seed)
        extra += len({i for _, i, _ in ride(road, seed=seed, noise_px=1.5)}) - 1
    assert extra <= 2
