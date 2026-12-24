"""Measure the motorcycle pipeline on simulated rides and print the tables.

    python scripts/evaluate_vision.py

The road, motion, fog and darkness are drawn. The first table uses made-up
detections with errors, missed frames and false boxes, so it tests everything
after the detector. The second runs the real detector on one pasted photo, which
is a poor picture of a car. Neither is accuracy on real roads.
"""

import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

# One thread per worker process. Otherwise they fight over the processor.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "edge"), str(ROOT / "edge" / "tests"), str(ROOT / "scripts")]

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import test_motion  # noqa: E402
from make_demo_clip import vehicle  # noqa: E402
from road_sim import CAMERA_HEIGHT, HFOV_DEG, HORIZON, Road, Thing  # noqa: E402

from avyukt_edge.camera import CameraState, Frame, HealthSnapshot  # noqa: E402
from avyukt_edge.detection import Detection, YoloxDetector  # noqa: E402
from avyukt_edge.location import Fix  # noqa: E402
from avyukt_edge.mobile import MobilePipeline  # noqa: E402
from avyukt_edge.motion import CameraGeometry, Motion  # noqa: E402
from avyukt_edge.node import NodeConfig  # noqa: E402
from avyukt_edge.obstruction import iou  # noqa: E402
from avyukt_edge.tracking import Track, Tracker  # noqa: E402

MODEL = ROOT / "models" / "yolox_nano.onnx"
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
OK = HealthSnapshot(CameraState.ONLINE, (), 0, 5, 0, 0, 0, 0, 0)
METRE = 1 / 111_195
SPEED, FPS, SECONDS, WORKERS = 14.0, 5, 4, 8
CONDITIONS = {
    "clear": {}, "strong shaking and leaning": {"shake_deg": 1.0, "lean_deg": 8},
    "low light": {"light": 0.3}, "night": {"light": 0.12}, "light fog": {"fog": 0.02},
    "dense fog": {"fog": 0.06}, "blurred": {"blur": 7}, "frame drops 30%": {"drop": 0.3},
    "another vehicle close ahead": {"hidden": True},
}
# (metres ahead at the start, own speed, metres to the right). Only the first is a hazard.
SCENES = {"stopped": (62, 0, 0), "same speed": (18, 14, 0), "slower, 10 m/s": (30, 10, 0),
          "parked beside the road": (62, 0, 6)}
SEEDS = 3
_shared = {}


class Recorder:
    """The real detector. Keeps what it saw, to compare trackers on the same input."""

    version = "yolox-nano"

    def __init__(self):
        self.found = []

    def detect(self, image):
        self.found = _shared["detector"].detect(image)
        return self.found


class MadeUpDetector:
    """True boxes with 1.5 px of error, 15% missed, and a false box in 10% of frames."""

    version = "made-up"

    def __init__(self, road, now, rng):
        self.road, self.now, self.rng = road, now, rng

    def detect(self, _image):
        rng, found = self.rng, []
        for thing in self.road.things:
            box = self.road.box(thing, self.now[0])
            if box and rng.random() > 0.15:
                found.append(Detection("car", rng.uniform(0.35, 0.9),
                                       tuple(np.array(box) + rng.normal(0, 1.5, 4))))
        if rng.random() < 0.1:
            x, y, w = rng.uniform(150, 450), rng.uniform(140, 220), rng.uniform(20, 90)
            found.append(Detection("car", 0.4, (x, y, x + w, y + 0.7 * w)))
        return found


def ride(job):
    condition, scene, seed = job
    if not _shared:
        cv2.setNumThreads(1)
        _shared.update(cutout=vehicle(), detector=YoloxDetector(
            MODEL, min_score=0.1))
    options = {"shake_deg": 0.3, "lean_deg": 4} | CONDITIONS[condition]
    drop, hidden = options.pop("drop", 0), options.pop("hidden", False)
    ahead, speed, across = SCENES[scene]
    things = [Thing(ahead + seed, speed, across, 3.4, 1.5)]
    if hidden:  # a grey van keeping pace, to the left
        things.append(Thing(11, SPEED, -1.6, 1.2, 1.6, "van"))
    road = Road(SPEED, things, seed=seed, cutout=_shared["cutout"], **options)
    rng, events, now = np.random.default_rng(seed), [], [0.0]

    class Gps:
        def read(self, _now, _clock):
            return Fix(road.travelled(now[0]) * METRE, 0.0, 5, SPEED, 0.0)

        def restart(self):
            pass

    config = NodeConfig(
        "SIM", None, None, "http://x", mode="mobile", simulated=True,
        camera={"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON})
    pipeline = MobilePipeline(config, lambda e: events.append((now[0], e)),
                              MadeUpDetector(road, now, rng), Gps())
    recorder, real_events, real = Recorder(), [], None
    if scene == "stopped":
        real = MobilePipeline(config, real_events.append, recorder, Gps())
    seen = []
    for t in np.arange(0, SECONDS, 1 / FPS):
        if rng.random() < drop:
            continue
        now[0] = t
        frame = Frame(road.frame(t), 0, t, START + timedelta(seconds=t), 1)
        pipeline.process(frame, OK)
        if real:
            real.process(frame, OK)
        seen.append((t, road.box(things[0], t), road.distance(things[0], t), recorder.found))
    found = [(road.distance(things[0], t), abs(e["latitude"] / METRE - things[0].ahead))
             for t, e in events if e["event_type"] == "stationary_obstruction"]
    reported = any(e["event_type"] == "stationary_obstruction" for e in real_events)
    return condition, scene, found, pipeline.visibility.visibility.value, seen, reported


HEIGHTS = {"car, 1.5 m": ("car", 1.5), "van seen as car, 2.3 m": ("car", 2.3),
           "car seen as truck, 1.5 m": ("truck", 1.5), "truck, 3.8 m": ("truck", 3.8)}
MOTIONS = {"stopped": (0, 60), "crawling 2 m/s": (2, 50), "5 m/s": (5, 40),
           "10 m/s": (10, 30), "same speed": (14, 25), "oncoming 8 m/s": (-8, 80)}
HORIZON_ERRORS = (0, 3, -3, 5, -5)
MANY = 20


def geometry_rides(job):
    """How many of MANY rides give an event. Boxes only, nothing is drawn."""
    height, motion, error = job
    label, metres = HEIGHTS[height]
    speed, ahead = MOTIONS[motion]
    test_motion.GEOMETRY = CameraGeometry(HFOV_DEG, CAMERA_HEIGHT, HORIZON + error / 360)
    events = 0
    for seed in range(MANY):
        road = Road(SPEED, [Thing(ahead, speed, label=label, height=metres)],
                    shake_deg=0.3, lean_deg=5, seed=seed)
        row = 0
        for _, _, result in test_motion.ride(road, seed=seed, noise_px=1.5):
            row = row + 1 if result.motion is Motion.STATIONARY and result.in_path else 0
            if row == 2:
                events += 1
                break
    return events


class NoPrediction(Tracker):
    def _match(self, tracks, detections, now):
        original, Track.predict = Track.predict, lambda track, _now: track.box
        try:
            return super()._match(tracks, detections, now)
        finally:
            Track.predict = original


def identities(tracker, seen):
    """(frames in which the vehicle was followed, number of identities it was given)."""
    ids = []
    for t, truth, _, found in seen:
        for track in tracker.update(found, t):
            if truth and track.last_seen == t and iou(track.box, truth) > 0.4:
                ids.append(track.id)
    return len(ids), len(set(ids))


def runtimes():
    """Agreement and speed of the two runtimes on the same frames."""
    cutout, frames = vehicle(), []
    for i, options in enumerate(({}, {"fog": 0.03}, {"light": 0.4}, {"blur": 5})):
        road = Road(SPEED, [Thing(34, 0, 0, 3.4, 1.5), Thing(45, 0, 4, 3.4, 1.5)],
                    seed=i, cutout=cutout, **options)
        frames += [road.frame(t) for t in np.arange(0, 2, 0.25)]
    frames.append(cv2.imread(str(ROOT / "samples" / "dog.jpg")))
    results, speed = {}, {}
    for name in ("opencv", "onnxruntime"):
        detector, times = YoloxDetector(MODEL, runtime=name), []
        detector.detect(frames[0])
        results[name] = []
        for frame in frames:
            start = time.perf_counter()
            results[name].append(detector.detect(frame))
            times.append((time.perf_counter() - start) * 1000)
        speed[name] = np.percentile(times, (50, 95))
    same, score, box, count = True, 0.0, 0.0, 0
    for a, b in zip(results["opencv"], results["onnxruntime"], strict=True):
        same &= [d.label for d in a] == [d.label for d in b]
        for p, q in zip(a, b, strict=False):
            count += 1
            score = max(score, abs(p.score - q.score))
            box = max(box, float(np.abs(np.subtract(p.box, q.box)).max()))
    print(f"\n### Detector runtimes\n\n{len(frames)} frames, {count} detections. "
          f"Same labels: {same}. Largest difference: score {score:.4f}, box {box:.3f} px.")
    for name, (middle, high) in speed.items():
        print(f"{name}: {middle:.0f} ms median, {high:.0f} ms P95")


def main():
    started = time.time()
    if not MODEL.is_file():
        raise SystemExit("models/yolox_nano.onnx is missing; see README.md")
    jobs = [(c, s, i) for c in CONDITIONS for s in SCENES for i in range(SEEDS)]
    with ProcessPoolExecutor(WORKERS) as pool:
        rides = list(pool.map(ride, jobs))
        sweep = [(h, m, e) for e in HORIZON_ERRORS for h in HEIGHTS for m in MOTIONS]
        rates = dict(zip(sweep, pool.map(geometry_rides, sweep, chunksize=4), strict=True))
    print("SIMULATED RIDES. Not evidence of accuracy on real roads.")
    print(f"\n### Stationary vehicle events ({SEEDS} rides per cell, {SPEED:.0f} m/s)\n")
    print("| Condition | " + " | ".join(SCENES) + " | Reported at "
          "| Largest position error |\n|---|" + "---|" * (len(SCENES) + 2))
    true = false = missed = 0
    real = []
    for condition in CONDITIONS:
        cells, at, error, near = [], [], [], []
        for scene in SCENES:
            mine = [r for r in rides if r[:2] == (condition, scene)]
            cells.append(str(sum(bool(r[2]) for r in mine)))
            count = sum(len(r[2]) for r in mine)
            if scene == "stopped":
                hits = sum(bool(r[2]) for r in mine)
                true, missed, false = true + hits, missed + SEEDS - hits, false + count - hits
                at += [d for r in mine for d, _ in r[2]]
                error += [e for r in mine for _, e in r[2]]
                near += [any(iou(d.box, box) > 0.4 and d.score >= 0.35 for d in found)
                         for r in mine for _, box, z, found in r[4] if box and 5 < z < 40]
                real.append(f"| {condition} | {np.mean(near):.0%} | "
                            f"{sum(r[5] for r in mine)} of {SEEDS} |")
            else:
                false += count
        print(f"| {condition} | " + " | ".join(cells) + " | "
              + (f"{np.median(at):.0f} m | {np.max(error):.0f} m |" if at else "- | - |"))
    print(f"\nTrue events {true}, missed {missed}, false {false}, "
          f"in {len(rides) * SECONDS / 60:.1f} simulated minutes.")
    print(f"\n### Vehicle size and horizon setting (events in {MANY} rides per vehicle type)\n")
    print("| Horizon error | " + " | ".join(MOTIONS) + " |\n|---|" + "---|" * len(MOTIONS))
    for error in HORIZON_ERRORS:
        print(f"| {error} px | " + " | ".join(
            ", ".join(str(rates[h, m, error]) for h in HEIGHTS) for m in MOTIONS) + " |")
    print("\nIn each cell: " + "; ".join(HEIGHTS) + ".")
    print("\n### Real detector on the pasted photo, stopped vehicle\n")
    print("| Condition | Seen in, frames from 5 to 40 m | Rides with an event |\n|---|---|---|")
    print("\n".join(real))
    print("\n### Visibility at the end of each ride\n")
    for condition in CONDITIONS:
        names = [r[3] for r in rides if r[0] == condition]
        print(f"- {condition}: " + ", ".join(f"{n} {names.count(n)}" for n in sorted(set(names))))
    print("\n### Trackers, on what the real detector saw\n\n"
          "| Tracker | Frames followed | Extra identities | ms per frame |\n|---|---|---|---|")
    followed = [r[4] for r in rides if r[1] == "stopped"]
    frames = sum(map(len, followed))
    for name, make in {
        "Overlap only": lambda: NoPrediction(second_pass=False),
        "Overlap and second pass": NoPrediction,
        "With prediction": lambda: Tracker(second_pass=False),
        "Prediction and second pass": Tracker,
    }.items():
        start = time.perf_counter()
        counts = [identities(make(), seen) for seen in followed]
        took = (time.perf_counter() - start) * 1000 / frames
        print(f"| {name} | {sum(a for a, _ in counts)} | "
              f"{sum(max(b - 1, 0) for _, b in counts)} | {took:.2f} |")
    runtimes()
    print(f"\nTook {time.time() - started:.0f} s")


if __name__ == "__main__":
    main()
