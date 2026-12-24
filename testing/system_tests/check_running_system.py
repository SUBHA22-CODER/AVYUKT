"""Start backend, PostgreSQL and camera node, then check them from outside.

    .venv\\Scripts\\python testing/system_tests/check_running_system.py

SIMULATED: the video is drawn, the positions are made up and no sensor is connected.
Uses only AVYUKT's own throwaway database container and removes it at the end.
"""

import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]
from run_demo import METRE, WORK, call  # noqa: E402

PORT = 8015
BASE = f"http://127.0.0.1:{PORT}"
DATABASE = "postgresql://test:test@127.0.0.1:55432/test"
COMPOSE = ["docker", "compose", "-f", str(ROOT / "compose.test.yml")]
results = []


def note(name, ok, detail=""):
    results.append(ok)
    print(f"{datetime.now():%H:%M:%S} {'PASS' if ok else 'FAIL'}  {name}  {detail}", flush=True)


def status(path, body=None, token=None):
    try:
        call(BASE + path, body, token)
        return 200
    except urllib.error.HTTPError as error:
        return error.code
    except OSError as error:
        return type(error).__name__


def page(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as answer:
        return answer.status, answer.read().decode()


def wait(condition, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := condition():
            return value
        time.sleep(0.5)
    return None


def check(token):
    note("backend runs", status("/api/v1/health/live") == 200)
    note("database answers and has the right tables", status("/api/v1/health/ready") == 200)
    for path in ("/", "/console"):
        code, text = page(path)
        note(f"page {path} is served", code == 200 and "<html" in text.lower())
    note("operator data needs the token", status("/api/v1/nodes") == 401
         and status("/api/v1/nodes", token="wrong-token-000000") == 401)
    note("events need a node key", status("/api/v1/events", {}) == 401)

    def online():
        nodes = call(f"{BASE}/api/v1/nodes", token=token)["nodes"]
        return nodes if nodes and nodes[0].get("camera_state") == "ONLINE" else None
    nodes = wait(online, 40) or call(f"{BASE}/api/v1/nodes", token=token)["nodes"]
    node = nodes[0] if nodes else {}
    note("camera node reports ONLINE", node.get("camera_state") == "ONLINE")
    note("node is marked as simulated", node.get("simulated") is True)
    print("  sensors shown:", {k: node.get(k) for k in node if "sensor" in k or "bmp" in k})

    rider = {"latitude": node["latitude"] + 600 * METRE, "longitude": node["longitude"],
             "accuracy_m": 8, "heading_deg": 180, "speed_mps": 14}
    away = rider | {"latitude": node["latitude"] - 600 * METRE}

    def warned():
        events = call(f"{BASE}/api/v1/events/nearby", rider)["events"]
        return [e for e in events if e["alert"]]
    alerts = wait(warned, 80) or []
    note("a rider who approaches is warned", bool(alerts), alerts[0]["message"] if alerts else "")
    note("a rider who is past it is not", not any(
        e["alert"] for e in call(f"{BASE}/api/v1/events/nearby", away)["events"]))
    stored = call(f"{BASE}/api/v1/events", token=token)["events"]
    note("events are stored", bool(stored), f"{len(stored)} events")

    subprocess.run([*COMPOSE, "stop", "-t", "2"], check=True, capture_output=True)
    note("without the database: running, but not ready",
         status("/api/v1/health/live") == 200 and status("/api/v1/health/ready") == 503)
    note("without the database: riders get an error, never 'no hazards'",
         status("/api/v1/events/nearby", rider) not in (200, 401, 422))


def main():
    print(f"SIMULATED INPUT. {datetime.now().astimezone().isoformat(timespec='seconds')}")
    subprocess.run([*COMPOSE, "up", "-d", "--wait"], check=True, capture_output=True)
    demo = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts/run_demo.py"), "--serve", "--port", str(PORT),
         "--database", DATABASE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    token = WORK / "admin-token.txt"
    try:
        if not wait(lambda: status("/api/v1/health") == 200 and token.exists(), 60):
            note("system starts", False)
        else:
            note("system starts", True)
            check(token.read_text())
    finally:
        for process in [*psutil.Process(demo.pid).children(recursive=True), demo]:
            process.kill()
        demo.wait()
        token.unlink(missing_ok=True)
        subprocess.run([*COMPOSE, "down"], check=True, capture_output=True)
    print(f"{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
