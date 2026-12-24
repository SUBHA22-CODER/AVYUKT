"""Ride two simulated motorcycles past hazards and check what other riders receive.

    python scripts/run_mobile_demo.py     # about half a minute, then a pass/fail report

The backend and the nodes are the real programs, talking over HTTP. The rides are
drawn: the road, the fog and the positions are made up, and the stopped vehicle is
a pasted photo, softened because the detector does not recognise it otherwise.
This shows that the parts work together. It says nothing about real roads.
"""

import argparse
import json
import secrets
import sys
import time

import cv2
from run_demo import METRE, ROOT, Rider, call, demo_database, python, wait_until_up

sys.path[:0] = [str(ROOT / "edge" / "tests")]
from make_demo_clip import vehicle  # noqa: E402
from road_sim import CAMERA_HEIGHT, HFOV_DEG, HORIZON, H, Road, Thing, W  # noqa: E402

WORK = ROOT / "clips" / "mobile-demo"
FPS, SPEED = 10, 14.0
CAR_AHEAD_M = 62
# Two roads far apart, so that no rider is near both.
RIDES = {
    "BIKE-CAR": (22.50, 88.30, 4.2, {"things": [Thing(CAR_AHEAD_M, 0, 0, 3.4, 1.5)], "blur": 7}),
    "BIKE-FOG": (22.60, 88.30, 14.0, {"fog": 0.06}),
}


def record(name, ride=None, folder=WORK, gps_lost=(0, 0)):
    """Write the clip and the matching positions of one ride north."""
    latitude, longitude, seconds, options = ride or RIDES[name]
    road = Road(SPEED, shake_deg=0.3, lean_deg=4, cutout=vehicle(), **options)
    clip = cv2.VideoWriter(
        str(folder / f"{name}.avi"), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (W, H))
    fixes = []
    for index in range(int(seconds * FPS)):
        t = index / FPS
        clip.write(road.frame(t))
        if not gps_lost[0] <= t < gps_lost[1]:
            fixes.append({"t": t, "latitude": latitude + road.travelled(t) * METRE,
                          "longitude": longitude, "accuracy_m": 5,
                          "speed_mps": SPEED, "heading_deg": 0})
    clip.release()
    (folder / f"{name}-location.json").write_text(json.dumps(fixes))


def rider(name, ride, north_m, heading):
    latitude, longitude = RIDES[ride][:2]
    return Rider(name, {"latitude": latitude, "longitude": longitude}, north_m, heading)


def check(base, admin, nodes):
    behind = rider("Rider behind on the same road", "BIKE-CAR", -400, 0)
    opposite = rider("Rider on the other side", "BIKE-CAR", 500, 180)
    fog_behind = rider("Rider behind, foggy road", "BIKE-FOG", -400, 0)
    fog_opposite = rider("Rider on the other side, foggy road", "BIKE-FOG", 800, 180)
    started = time.monotonic()
    while any(n.poll() is None for n in nodes) and time.monotonic() - started < 60:
        for one in (behind, opposite, fog_behind, fog_opposite):
            one.poll(base, time.monotonic() - started)
        time.sleep(0.4)
    for one in (behind, opposite, fog_behind, fog_opposite):
        one.poll(base, time.monotonic() - started)
    events = call(f"{base}/api/v1/events", token=admin)["events"]
    blocked, fog = "stationary_obstruction", "visibility_degradation"
    cars = [e for e in events if e["event_type"] == blocked]
    error = (abs(cars[0]["latitude"] - RIDES["BIKE-CAR"][0]) / METRE - CAR_AHEAD_M
             if cars else None)
    checks = {
        "rider behind warned of the stopped vehicle": behind.got(blocked),
        "rider on the other side not warned of it": not opposite.got(blocked),
        "one vehicle made exactly one event": len(cars) == 1,
        "its position is within 25 m": error is not None and abs(error) < 25,
        "rider behind warned of severe fog": fog_behind.got(fog, "SEVERE"),
        "rider on the other side warned of fog too": fog_opposite.got(fog, "SEVERE"),
        "warnings remain after the motorcycles have gone":
            not (behind.gone_at or fog_behind.gone_at),
        "every event is marked as simulated": bool(events) and all(
            e["simulated"] for e in events),
    }
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if error is not None:
        print(f"Position error along the road: {error:+.1f} m")
    return all(checks.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--database", help="PostgreSQL server to use instead of a SQLite file")
    args = parser.parse_args()
    model = ROOT / "models" / "yolox_nano.onnx"
    for needed in (model, ROOT / "samples" / "dog.jpg"):
        if not needed.is_file():
            raise SystemExit(f"{needed.name} is missing; see README.md")
    WORK.mkdir(parents=True, exist_ok=True)
    for old in WORK.glob("demo.db*"):
        old.unlink()
    with demo_database(args.database, WORK / "demo.db") as database:
        return run(args, database, model)


def run(args, database, model):
    base = f"http://127.0.0.1:{args.port}"
    keys = {name: secrets.token_urlsafe(24) for name in RIDES}
    admin = secrets.token_urlsafe(24)
    for name in RIDES:
        record(name)
        (WORK / f"{name}.json").write_text(json.dumps({
            "node_id": name, "mode": "mobile", "camera_id": "drawn", "sample_fps": 5,
            "backend_url": base, "model": str(model), "simulated": True,
            "camera": {"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON}}))
    processes = []
    try:
        backend = python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment",
            "--port", str(args.port), "--no-access-log", "--log-level", "warning",
            cwd="backend", AVYUKT_NODE_KEYS=",".join(f"{n}={k}" for n, k in keys.items()),
            AVYUKT_ADMIN_TOKEN=admin, AVYUKT_DATABASE=database)
        processes.append(backend)
        wait_until_up(base, backend)
        nodes = [python("-m", "avyukt_edge.node", "--config", str(WORK / f"{name}.json"),
                        "--file", str(WORK / f"{name}.avi"),
                        "--location", str(WORK / f"{name}-location.json"),
                        cwd="edge", AVYUKT_NODE_KEY=keys[name]) for name in RIDES]
        processes += nodes
        return 0 if check(base, admin, nodes) else 1
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
