"""One ride through every kind of trouble, from video frame to rider, with pass or fail.

    python scripts/run_integration.py     # about a minute

Backend and node are the real programs in separate processes, talking over HTTP
through a connection that is made to fail. The video, the positions and the riders
are made up, so this shows that nothing gets lost. It says nothing about real roads.
"""

import argparse
import json
import secrets
import sqlite3
import sys
import time
from datetime import datetime, timezone

import run_mobile_demo as demo
from bad_network import BadNetwork
from run_demo import METRE, ROOT, call, demo_database, python, wait_until_up
from run_mobile_demo import CAMERA_HEIGHT, CAR_AHEAD_M, HFOV_DEG, HORIZON

WORK = ROOT / "clips" / "integration"
NODE = "BIKE-CAR"
QUIET = (22.52, 88.30, 36.0, {})  # an empty road; the GPS fails on the way
GPS_LOST = (3, 11)


def waiting_events():
    """What is in the node's queue file, without changing it."""
    path = WORK / "queue.db"
    if not path.exists():
        return []
    db = sqlite3.connect(path)
    try:
        return [json.loads(row) for [row] in db.execute("SELECT event FROM queue")]
    except sqlite3.OperationalError:  # the node is just creating it
        return []
    finally:
        db.close()


def wait_for(condition, seconds, process=None):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        if process is not None and process.poll() is not None:
            return bool(condition())
        time.sleep(0.2)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8140)
    parser.add_argument("--database", help="PostgreSQL server to use instead of a SQLite file")
    args = parser.parse_args()
    model = ROOT / "models" / "yolox_nano.onnx"
    for needed in (model, ROOT / "samples" / "dog.jpg"):
        if not needed.is_file():
            raise SystemExit(f"{needed.name} is missing; see README.md")
    WORK.mkdir(parents=True, exist_ok=True)
    for old in [*WORK.glob("demo.db*"), *WORK.glob("queue.db*")]:
        old.unlink()
    with demo_database(args.database, WORK / "demo.db") as database:
        return 0 if run(args.port, database, model) else 1


def run(port, database, model) -> bool:
    base = f"http://127.0.0.1:{port}"
    key, admin = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    network = BadNetwork(port, "refuse")
    demo.record(NODE, folder=WORK)
    demo.record("QUIET", QUIET, WORK, GPS_LOST)
    (WORK / "node.json").write_text(json.dumps({
        "node_id": NODE, "mode": "mobile", "camera_id": "drawn", "sample_fps": 5,
        "backend_url": network.url, "model": str(model), "simulated": True,
        "queue_file": "queue.db",
        "camera": {"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON}}))
    behind = demo.rider("Rider behind on the same road", NODE, -400, 0)
    opposite = demo.rider("Rider on the other side", NODE, 500, 180)
    started, processes, checks = time.monotonic(), [], {}

    def say(text):
        print(f"[{time.monotonic() - started:5.1f}s] {text}", flush=True)

    def poll():
        for one in (behind, opposite):
            one.poll(base, time.monotonic() - started)
        return behind.got("stationary_obstruction")

    def start_backend():
        process = python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment",
            "--port", str(port), "--no-access-log", "--log-level", "warning", cwd="backend",
            AVYUKT_NODE_KEYS=f"{NODE}={key}", AVYUKT_ADMIN_TOKEN=admin, AVYUKT_DATABASE=database)
        processes.append(process)
        wait_until_up(base, process)
        return process

    def start_node(clip):
        process = python(
            "-m", "avyukt_edge.node", "--config", str(WORK / "node.json"),
            "--file", str(WORK / f"{clip}.avi"),
            "--location", str(WORK / f"{clip}-location.json"), cwd="edge", AVYUKT_NODE_KEY=key)
        processes.append(process)
        return process

    def car_events(events):
        return [e for e in events if e["event_type"] == "stationary_obstruction"]

    try:
        backend = start_backend()
        say("the network is down; the ride begins")
        cut = time.monotonic()
        node = start_node(NODE)
        checks["video is processed and the hazard found without a network"] = wait_for(
            lambda: car_events(waiting_events()), 30, node)
        found = time.monotonic()
        node.kill()
        node.wait()
        say("the node loses power with its events unsent")
        [car] = car_events(waiting_events()) or [{"event_id": None}]
        checks["the hazard is on the node's disk after the power loss"] = bool(car["event_id"])
        checks["riders were told nothing while the network was down"] = not poll()

        node = start_node("QUIET")
        network.mode = "portal"
        # Long enough after the discovery to tell the two times apart, on a slow computer too.
        time.sleep(max(4, 10 - (time.monotonic() - cut), 9 - (time.monotonic() - found)))
        network.mode = "lose_answer"
        say(f"network back after {time.monotonic() - cut:.0f} s, but answers get lost")
        checks["the hazard arrives although its answer is lost"] = wait_for(
            lambda: car_events(call(f"{base}/api/v1/events", token=admin)["events"]), 15, node)
        checks["without an answer the node keeps it"] = bool(car_events(waiting_events()))
        say("the backend is killed and started again")
        backend.kill()
        backend.wait()
        backend = start_backend()
        network.mode = "ok"
        say("everything works again")
        checks["rider behind is warned"] = wait_for(poll, 25)
        wait_for(lambda: poll() and node.poll() is not None, 40)

        events = call(f"{base}/api/v1/events", token=admin)["events"]
        [status] = call(f"{base}/api/v1/nodes", token=admin)["nodes"]
        cars = car_events(events)
        faults = {e["health_state"]: e["state"] for e in events if e["health_state"]}
        checks["rider on the other side is never warned"] = not opposite.alerts
        checks["the hazard is stored exactly once, under its first name"] = (
            [e["event_id"] for e in cars] == [car["event_id"]])
        if cars:
            seen, came = (datetime.fromisoformat(cars[0][n])
                          for n in ("observed_at", "received_at"))
            checks["it keeps the time it was seen, not when it arrived"] = (
                (came - seen).total_seconds() > 8
                and seen == datetime.fromisoformat(car["observed_at"]))
            error = (cars[0]["latitude"] - demo.RIDES[NODE][0]) / METRE - CAR_AHEAD_M
            checks["its position is within 25 m"] = abs(error) < 25
        checks["GPS loss and recovery are on record"] = (
            faults.get("LOCATION_UNAVAILABLE") == "CLEARED")
        checks["the network fault is on record"] = "BACKEND_UNREACHABLE" in faults
        checks["the node reports a good position again, but not which"] = (
            status["location_state"], status["latitude"]) == ("OK", None)
        checks["nothing is left waiting, refused or dropped"] = (
            waiting_events() == [] and status["rejected_events"] == 0
            and status["discarded_events"] == 0)
        checks["everything is marked as simulated"] = all(e["simulated"] for e in events)
    finally:
        network.close()
        for process in processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    print(f"Finished {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC")
    return all(checks.values())


if __name__ == "__main__":
    sys.exit(main())
