"""Start the Docker setup from nothing and check that it keeps its promises.

    python scripts/check_compose.py                  # about three minutes, then a report
    python scripts/check_compose.py --part outages   # only one part: setup or outages

Each part uses its own project name, port, keys and data, and removes them afterwards,
so both can run at the same time.
Your normal `docker compose` data is not touched.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "edge"), str(ROOT / "scripts")]

from make_env import contents  # noqa: E402

from avyukt_edge.publisher import HttpTransport, Publisher  # noqa: E402
from avyukt_edge.queue import EventQueue  # noqa: E402

PORTS = {"setup": 8011, "outages": 8012}
BASE = ""  # set by main
RIDER = {"latitude": 22.505, "longitude": 88.30, "accuracy_m": 8, "heading_deg": 180,
         "speed_mps": 14}


def request(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    call = urllib.request.Request(BASE + path, data, headers, method=method)
    try:
        with urllib.request.urlopen(call, timeout=10) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        with error:
            return error.code, json.load(error)


def event(node_id, ttl=600, age=0, **changes):
    observed = datetime.now(timezone.utc) - timedelta(seconds=age)
    return {
        "schema_version": "2.0", "event_id": str(uuid.uuid4()), "node_id": node_id,
        "event_type": "stationary_obstruction", "source_type": "mobile_camera",
        "severity": "HIGH", "latitude": 22.50, "longitude": 88.30,
        "location_quality": "ESTIMATED", "location_accuracy_m": 10, "road_direction_deg": 180,
        "confidence": 0.8, "validation_state": "CONFIRMED", "detector_version": "check",
        "simulated": True, "observed_at": observed.isoformat(),
        "created_at": observed.isoformat(),
        "expires_at": (observed + timedelta(seconds=ttl)).isoformat(),
    } | changes


def nearby(**changes):
    return {e["event_id"]: e for e in request(
        "POST", "/api/v1/events/nearby", RIDER | changes)[1]["events"]}


def wait_for(condition, seconds=40):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if condition():
                return True
        except OSError:
            pass
        time.sleep(0.3)
    return False


def ready():
    return request("GET", "/api/v1/health/ready")[0] == 200


def run(part, env_file, folder):
    settings = dict(line.split("=", 1) for line in env_file.read_text().splitlines()[1:])
    admin = settings["AVYUKT_ADMIN_TOKEN"]
    environment = {k: v for k, v in os.environ.items() if not k.startswith("AVYUKT_")}

    def compose(*args):
        subprocess.run(
            ["docker", "compose", "-p", f"avyukt-check-{part}", "--env-file", str(env_file),
             "-f", str(ROOT / "compose.yml"), *args],
            check=True, env=environment, stdout=subprocess.DEVNULL,
            stderr=None if args[0] == "up" else subprocess.DEVNULL)

    checks = {}
    try:
        compose("up", "-d", "--build", "--wait")
        checks["starts from nothing and is ready"] = ready()
        if part == "outages":
            outages(compose, admin, checks)
            return report(checks)

        key = request("POST", "/api/v1/nodes/register", {"node_id": "BIKE-1"}, admin)[1]["key"]
        send = lambda e: request("POST", "/api/v1/events", e, key)  # noqa: E731
        first, brief = event("BIKE-1"), event("BIKE-1", ttl=6, latitude=22.501)
        answers = [send(first)[1]["result"] for _ in range(5)]
        checks["same event sent five times is stored once"] = (
            answers == ["created"] + ["duplicate"] * 4)
        send(brief)
        checks["both hazards reach the rider"] = {first["event_id"], brief["event_id"]} <= set(
            nearby())
        checks["expired event stops by itself"] = wait_for(
            lambda: brief["event_id"] not in nearby(), 12) and first["event_id"] in nearby()

        # The database goes away while the backend keeps running.
        compose("stop", "db")
        lost = event("BIKE-1", latitude=22.502)
        checks["without a database nothing is falsely accepted"] = send(lost)[0] == 503
        compose("start", "db")
        checks["recovers without a restart when it returns"] = wait_for(ready)

        # A node keeps working while the whole server is off.
        compose("stop", "api", "db")
        queue_file = folder / "queue.db"
        publisher = Publisher(HttpTransport(BASE, key), dict, queue=EventQueue(queue_file))
        publisher.start()
        late = [event("BIKE-1", age=300, latitude=22.4990 - i * 0.0001) for i in range(20)]
        over = event("BIKE-1", age=700, ttl=600)
        for item in [*late, over]:
            publisher.publish(item)
        publisher.stop(flush_s=1)  # the node loses power with its events still waiting
        compose("start", "db", "api")
        wait_for(ready)
        publisher = Publisher(HttpTransport(BASE, key), dict, queue=EventQueue(queue_file))
        checks["node still holds its events after a restart"] = publisher.pending == 21
        publisher.start()
        wait_for(lambda: publisher.pending == 0)
        publisher.stop()
        stored = request("GET", "/api/v1/events", token=admin)[1]["events"]
        ids = [e["event_id"] for e in stored]
        checks["20 offline events delivered once each"] = (
            all(ids.count(e["event_id"]) == 1 for e in late) and publisher.discarded == 1)
        found = nearby()
        checks["late but valid events warn the rider"] = all(
            e["event_id"] in found and found[e["event_id"]]["alert"] for e in late)

        # Containers are replaced; only the volume stays.
        before = {e["event_id"]: e["state"] for e in stored}
        compose("down")
        compose("up", "-d", "--wait")
        after = {e["event_id"]: e["state"] for e in request(
            "GET", "/api/v1/events", token=admin)[1]["events"]}
        checks["events survive new containers"] = before == after and len(after) == 22
        checks["registered node key survives too"] = send(first)[1].get("result") == "duplicate"
    finally:
        compose("down", "--volumes")
    return report(checks)


class Bike:
    """The real sender with a disk queue, and made-up events."""

    def __init__(self, name, admin, folder):
        self.name, self.sent = name, []
        key = request("POST", "/api/v1/nodes/register", {"node_id": name}, admin)[1]["key"]
        self.publisher = Publisher(
            HttpTransport(BASE, key), self.heartbeat, max_backoff_s=3,
            queue=EventQueue(folder / f"{name}.db"))
        self.publisher.start()

    def heartbeat(self):
        return {"schema_version": "2.0", "node_id": self.name, "mode": "mobile",
                "latitude": None, "longitude": None, "software_version": "check",
                "sent_at": datetime.now(timezone.utc).isoformat(), "camera_state": "ONLINE"}

    def report(self, count):
        for _ in range(count):
            self.sent.append(event(self.name))
            self.publisher.publish(self.sent[-1])
            time.sleep(0.1)


def outages(compose, admin, checks):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        bikes = [Bike(f"BIKE-{i}", admin, Path(folder)) for i in range(3)]

        def during(count, *actions):
            """Every bike reports events while the actions are carried out."""
            threads = [threading.Thread(target=b.report, args=(count,)) for b in bikes]
            for thread in threads:
                thread.start()
            time.sleep(0.5)
            for action in actions:
                action()
            for thread in threads:
                thread.join()
            return wait_for(lambda: not any(b.publisher.pending for b in bikes))

        def differs():
            """True unless the table holds exactly the events that were sent."""
            stored = subprocess.run(
                ["docker", "exec", "avyukt-check-outages-db-1", "psql", "-U", "avyukt", "-Atc",
                 "SELECT event_id FROM hazard_events"], check=True, capture_output=True,
                text=True).stdout.split()
            return sorted(stored) != sorted(e["event_id"] for b in bikes for e in b.sent)

        try:
            checks["database killed during delivery: all events stored once"] = during(
                30, lambda: compose("kill", "db"), lambda: compose("start", "db")
            ) and not differs()
            checks["backend restarted during delivery: all events stored once"] = during(
                20, lambda: compose("restart", "api")) and not differs()

            seen = {}

            def frozen():
                compose("pause", "db")
                time.sleep(8)
                seen["live"] = request("GET", "/api/v1/health/live")[0] == 200
                seen["waiting"] = sum(b.publisher.pending for b in bikes)
                compose("unpause", "db")

            # Three seconds of events, so that a slow "pause" still falls among them.
            delivered = during(30, frozen)
            checks["database frozen: backend still answers"] = seen["live"]
            checks["database frozen: events wait on the nodes"] = seen["waiting"] > 0
            checks["database thawed: all events stored once"] = delivered and not differs()
            checks["no event was refused or dropped"] = not any(
                b.publisher.rejected + b.publisher.discarded for b in bikes)
            nodes = request("GET", "/api/v1/nodes", token=admin)[1]["nodes"]
            checks["all nodes are shown as online again"] = (
                len(nodes) == 3 and all(n["online"] for n in nodes))
        finally:
            for bike in bikes:
                bike.publisher.stop(flush_s=0)


def report(checks) -> bool:
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    return all(checks.values())


def main() -> int:
    global BASE
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--part", choices=PORTS)
    part = parser.parse_args().part
    if part is None:  # separate programs, so that nothing is shared
        return max(subprocess.run([sys.executable, __file__, "--part", p]).returncode
                   for p in PORTS)
    BASE = f"http://127.0.0.1:{PORTS[part]}"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        env_file = Path(folder) / "check.env"
        env_file.write_text(contents(port=PORTS[part]), encoding="utf-8")
        return 0 if run(part, env_file, Path(folder)) else 1


if __name__ == "__main__":
    sys.exit(main())
