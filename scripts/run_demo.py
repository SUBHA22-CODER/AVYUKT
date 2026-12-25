"""Run the whole system on the demo clip and check what riders receive.

    python scripts/run_demo.py            # about two minutes, then a pass/fail report
    python scripts/run_demo.py --serve    # keeps running so you can open the pages

Backend and node run as separate processes and talk over HTTP, as they would in
use. Only the video and the riders' positions are artificial.
"""

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "clips" / "demo-run"
METRE = 1 / 111_195  # degrees of latitude
CLIP_S = 76


def python(*args, cwd, **env):
    return subprocess.Popen(
        [sys.executable, *args], cwd=ROOT / cwd, env=os.environ | env)


@contextmanager
def demo_database(server, file):
    """The SQLite file, or a new database on a PostgreSQL server that is removed afterwards."""
    if not server:
        yield str(file)
        return
    import psycopg
    sys.path.insert(0, str(ROOT / "backend"))
    from avyukt_backend.database import upgrade
    name = f"avyukt_demo_{secrets.token_hex(6)}"
    with psycopg.connect(server, autocommit=True) as db:
        db.execute(f"CREATE DATABASE {name}")
        try:
            url = server.rsplit("/", 1)[0] + "/" + name
            upgrade(url)
            print("Database: PostgreSQL", flush=True)
            yield url
        finally:
            db.execute(f"DROP DATABASE {name} WITH (FORCE)")


def call(url, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=5) as r:
        return json.load(r)


def refuse_used_port(port):
    """Windows lets two programs share a port; pages would then reach the wrong one."""
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            raise SystemExit(f"port {port} is in use by another program; choose one with --port")


def wait_until_up(base, process):
    for _ in range(100):
        if process.poll() is not None:
            break
        try:
            return call(f"{base}/api/v1/health")
        except OSError:
            time.sleep(0.2)
    raise SystemExit("the backend did not start; is the port already in use?")


def prepare(base):
    """Write the demo config and calibrate it from the clear clip."""
    for name in ("models/yolox_nano.onnx", "samples/dog.jpg"):
        if not (ROOT / name).is_file():
            raise SystemExit(f"{name} is missing; see README.md")
    if not (ROOT / "clips/demo.avi").is_file() or not (ROOT / "clips/clear.avi").is_file():
        subprocess.run([sys.executable, ROOT / "scripts/make_demo_clip.py"], check=True)
    WORK.mkdir(parents=True, exist_ok=True)
    for old in WORK.glob("demo.db*"):
        old.unlink()
    config = json.loads((ROOT / "config/node.example.json").read_text())
    config |= {
        "backend_url": base, "label": "Demo node (recorded clip)", "simulated": True,
        "model": str(ROOT / "models/yolox_nano.onnx"),
        "visibility_reference": str(WORK / "reference.json"),
    }
    (WORK / "node.json").write_text(json.dumps(config, indent=2))
    subprocess.run(
        [sys.executable, "-m", "avyukt_edge.setup_node", "--config", WORK / "node.json",
         "--file", ROOT / "clips/clear.avi", "--preview", WORK / "lane_preview.png"],
        cwd=ROOT / "edge", check=True)
    return config


class Rider:
    def __init__(self, name, node, north_m, heading):
        self.name = name
        self.body = {
            "latitude": node["latitude"] + north_m * METRE, "longitude": node["longitude"],
            "accuracy_m": 8, "heading_deg": heading, "speed_mps": 14,
        }
        self.alerts = {}  # (event id, visibility class) -> details
        self.gone_at = {}

    def poll(self, base, elapsed):
        answer = call(f"{base}/api/v1/events/nearby", self.body)
        alerts = {(e["event_id"], e["visibility_class"]): e
                  for e in answer["events"] if e["alert"]}
        for key, event in alerts.items():
            if key not in self.alerts:
                self.alerts[key] = {
                    "type": event["event_type"], "class": event["visibility_class"],
                    "at_s": round(elapsed, 1), "age_s": event["age_s"],
                }
                print(f"[{elapsed:5.1f}s] {self.name}: {event['message']} "
                      f"({event['distance_m']:.0f} m, {event['match']}, "
                      f"observed {event['age_s']} s earlier)", flush=True)
        for key in self.alerts:
            if key not in alerts and key not in self.gone_at:
                self.gone_at[key] = round(elapsed, 1)
                print(f"[{elapsed:5.1f}s] {self.name}: {self.alerts[key]['type']} "
                      f"{self.alerts[key]['class'] or ''} no longer alerting", flush=True)
        return answer["coverage"]

    def got(self, kind, visibility=None):
        return any(a["type"] == kind and a["class"] == visibility for a in self.alerts.values())


def check(base, node_process, config, admin):
    toward = Rider("Rider approaching", config, 600, 180)
    opposite = Rider("Rider on the other side", config, -600, 0)
    passed = Rider("Rider already past", config, -600, 180)
    started, turn, node_view = time.monotonic(), 0, None
    while (elapsed := time.monotonic() - started) < CLIP_S - 1:
        toward.poll(base, elapsed)
        if turn % 5 == 0:
            opposite.poll(base, elapsed)
            passed.poll(base, elapsed)
        if turn % 25 == 0:
            nodes = call(f"{base}/api/v1/nodes", token=admin)["nodes"]
            node_view = nodes[0] if nodes else node_view
        turn += 1
        time.sleep(0.4)
    events = call(f"{base}/api/v1/events", token=admin)["events"]
    node_process.wait(timeout=30)
    print("Node stopped. Waiting for the backend to notice.", flush=True)
    stopped, coverage = time.monotonic(), None
    while coverage != "NONE" and time.monotonic() - stopped < 30:
        coverage = toward.poll(base, time.monotonic() - started)
        time.sleep(1)

    blocked, fog = "stationary_obstruction", "visibility_degradation"
    obstruction_histories = [
        [step["state"] for step in e["history"]] for e in events if e["event_type"] == blocked]
    checks = {
        "approaching rider warned of the stopped vehicle": toward.got(blocked),
        "approaching rider warned of reduced visibility": toward.got(fog, "REDUCED"),
        "approaching rider warned again when it became severe": toward.got(fog, "SEVERE"),
        "opposite rider not warned of the stopped vehicle": not opposite.got(blocked),
        "opposite rider warned of fog, which affects both sides": opposite.got(fog, "REDUCED"),
        "rider already past received nothing": not passed.alerts,
        "one vehicle made exactly one event, which was cleared":
            obstruction_histories == [["CANDIDATE", "CONFIRMED", "CLEARED"]],
        "stopped node no longer counts as coverage": coverage == "NONE",
    }
    result = {
        "checks": checks,
        "observation_to_rider_s": [a["age_s"] for a in toward.alerts.values()],
        "node": {k: (node_view or {}).get(k) for k in (
            "received_fps", "processing_ms_median", "processing_ms_p95",
            "process_cpu_percent", "process_memory_mb", "publish_failures")},
        "events": [{k: e[k] for k in ("event_type", "object_label", "confidence", "history")}
                   for e in events],
    }
    (WORK / "result.json").write_text(json.dumps(result, indent=2))
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    print("Observation to rider:", result["observation_to_rider_s"], "s")
    print("Node:", result["node"])
    return all(checks.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--serve", action="store_true", help="repeat the clip until Ctrl+C")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--database", help="PostgreSQL server to use instead of a SQLite file")
    args = parser.parse_args()
    refuse_used_port(args.port)
    with demo_database(args.database, WORK / "demo.db") as database:
        return run(args, database)


def run(args, database):
    base = f"http://127.0.0.1:{args.port}"
    config = prepare(base)
    node_key, admin = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    processes = []
    try:
        backend = python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment",
            "--port", str(args.port), "--no-access-log", "--log-level", "warning",
            cwd="backend", AVYUKT_NODE_KEYS=f"{config['node_id']}={node_key}",
            AVYUKT_ADMIN_TOKEN=admin, AVYUKT_DATABASE=database)
        processes.append(backend)
        wait_until_up(base, backend)
        clip = ["-m", "avyukt_edge.node", "--config", str(WORK / "node.json"),
                "--file", str(ROOT / "clips/demo.avi")]
        node = python(*clip, *(["--loop"] if args.serve else []),
                      cwd="edge", AVYUKT_NODE_KEY=node_key)
        processes.append(node)
        if not args.serve:
            return 0 if check(base, node, config, admin) else 1
        (WORK / "admin-token.txt").write_text(admin)
        print(f"Rider app: {base}/  (choose 'Simulate a ride')")
        print(f"Console:   {base}/console  (token in {WORK / 'admin-token.txt'})")
        print("Press Ctrl+C to stop.", flush=True)
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
        print("a process stopped unexpectedly", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait(timeout=10)
        (WORK / "admin-token.txt").unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
