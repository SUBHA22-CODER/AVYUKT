"""See whether memory grows with the amount of work. Short, with fixed limits.

    python scripts/check_memory_work.py a    # backend: 5,000 requests in 10 batches
    python scripts/check_memory_work.py b    # camera program: 9,000 pictures in 10 batches

This does NOT replace the 30-minute run: growth that depends on time stays hidden.
It watches private memory, which stays counted when Windows moves it out of RAM.

It ends at once if this computer's memory reaches 90 %, the watched process needs
500 MB, restarts, stops or makes an error, or the time limit is reached. The amounts
are fixed in the program. A part that already has a result is not run again.
"""

import argparse
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psutil
import run_demo
from run_demo import ROOT, python, wait_until_up

MAX_SYSTEM_PERCENT, START_BELOW_PERCENT, MAX_PROCESS_MB = 90, 88, 500
BATCHES, REQUESTS_PER_BATCH, PICTURES_PER_BATCH = 10, 500, 900
MAX_SECONDS = {"a": 300, "b": 900}
WARM_UP_BATCHES, CLEAR_GROWTH_MB = 3, 5  # chosen before the first run
RESULTS, WORK = ROOT / "docs" / "evidence", ROOT / "clips" / "memory-check"
KEY, ADMIN = "AVYUKT_CHECK_KEY", "AVYUKT_CHECK_ADMIN"


class Stopped(Exception):
    pass


class Watch:
    """Samples the computer and one process every second, and ends that process at a limit."""

    def __init__(self, started_process, part):
        launcher = psutil.Process(started_process.pid)
        # On Windows a virtual environment starts the real program as a child.
        self.process = next(iter(launcher.children(recursive=True)), launcher)
        self._launcher = launcher
        self._limit_s = MAX_SECONDS[part]
        self._started = time.monotonic()
        self._lock = threading.Lock()
        self._done = threading.Event()
        self.samples, self.reason = [], None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def sample(self, label):
        """Measure now. Raises Stopped if a limit is reached."""
        with self._lock:
            if self.reason:
                raise Stopped(self.reason)
            system = psutil.virtual_memory()
            entry = {"at_s": round(time.monotonic() - self._started, 1), "label": label,
                     "system_percent": system.percent,
                     "system_available_mb": round(system.available / 1e6)}
            try:
                if not self.process.is_running():  # also notices another process with its id
                    raise psutil.NoSuchProcess(self.process.pid)
                memory = self.process.memory_info()
                private = getattr(memory, "private", None)
                if private is None:  # not Windows
                    private = self.process.memory_full_info().uss
            except psutil.NoSuchProcess:
                self._stop("the watched process ended or restarted")
                raise Stopped(self.reason) from None
            entry |= {"private_mb": round(private / 1e6, 2),
                      "in_ram_mb": round(memory.rss / 1e6, 2)}
            self.samples.append(entry)
            if system.percent >= MAX_SYSTEM_PERCENT:
                self._stop(f"this computer's memory reached {system.percent} %")
            elif private / 1e6 >= MAX_PROCESS_MB:
                self._stop(f"the process needs {private / 1e6:.0f} MB")
            elif entry["at_s"] > self._limit_s:
                self._stop(f"the time limit of {self._limit_s} s was reached")
            if self.reason:
                raise Stopped(self.reason)
            return entry

    def _stop(self, reason):
        self.reason = reason
        for process in (self.process, self._launcher):
            try:
                process.kill()
            except psutil.NoSuchProcess:
                pass

    def _run(self):
        try:
            while not self._done.wait(1):
                self.sample("interval")
        except Stopped:
            pass

    def finish(self):
        self._done.set()
        self._thread.join(timeout=5)


# --- Part A: the backend -----------------------------------------------------

def make_app():
    """The real backend. Only its rate limits are raised, or they would end the test."""
    from avyukt_backend.app import Settings, create_app
    return create_app(Settings(
        {"NODE-01": os.environ[KEY]}, os.environ[ADMIN], os.environ["AVYUKT_DATABASE"],
        node_requests_per_minute=10 ** 6, rider_requests_per_minute=10 ** 6))


def request_number(number, node, admin):
    """The same mixture in every batch: of ten requests, five are rider searches."""
    now = datetime.now(timezone.utc)
    kind = number % 10
    if kind < 5:
        return "POST", "/api/v1/events/nearby", {
            "latitude": 22.575, "longitude": 88.36, "accuracy_m": 8, "heading_deg": 180,
            "speed_mps": 14}, {}
    if kind < 7:
        return "POST", "/api/v1/nodes/heartbeat", {
            "schema_version": "2.0", "node_id": "NODE-01", "latitude": 22.57,
            "longitude": 88.36, "software_version": "check", "camera_state": "ONLINE",
            "sent_at": now.isoformat()}, node
    if kind == 7:
        # The first five are near the rider. All later ones are far away, so that the
        # answers to riders stay the same size.
        near = number < 50
        return "POST", "/api/v1/events", {
            "schema_version": "2.0", "event_id": str(uuid.uuid4()), "node_id": "NODE-01",
            "event_type": "stationary_obstruction", "source_type": "roadside_camera",
            "severity": "HIGH", "latitude": 22.57 - number / 1e5 if near else 10.0,
            "longitude": 88.36, "location_quality": "ESTIMATED", "location_accuracy_m": 10,
            "road_direction_deg": 180, "confidence": 0.8, "validation_state": "CONFIRMED",
            "detector_version": "check", "simulated": True, "observed_at": now.isoformat(),
            "created_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=600)).isoformat()}, node
    if kind == 8:
        return "GET", "/api/v1/nodes", None, admin
    status = "active" if number % 20 == 9 else "closed"
    return "GET", f"/api/v1/events?status={status}", None, admin


def part_a(port, started):
    with socket.socket() as link:
        link.settimeout(2)
        if link.connect_ex(("127.0.0.1", port)) == 0:  # never send requests to a stranger
            raise Stopped(f"port {port} is used by another program")
    for old in WORK.glob("check.db*"):
        old.unlink()
    key, admin = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    backend = python(
        "-m", "uvicorn", "--factory", "check_memory_work:make_app", "--port", str(port),
        "--no-access-log", "--log-level", "warning", cwd="scripts",
        PYTHONPATH=str(ROOT / "backend"), PYTHONDONTWRITEBYTECODE="1",
        AVYUKT_DATABASE=str(WORK / "check.db"), **{KEY: key, ADMIN: admin})
    started.append(backend)
    wait_until_up(f"http://127.0.0.1:{port}", backend)
    watch = Watch(backend, "a")
    headers = [{"Authorization": f"Bearer {k}"} for k in (key, admin)]

    def work():
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        done = 0
        for batch in range(1, BATCHES + 1):
            watch.sample(f"before batch {batch}")
            for _ in range(REQUESTS_PER_BATCH):
                if watch.reason:
                    raise Stopped(watch.reason)
                method, path, body, extra = request_number(done, *headers)
                data = None if body is None else json.dumps(body).encode()
                try:
                    link.request(method, path, data, {"Content-Type": "application/json"} | extra)
                    answer = link.getresponse()
                    answer.read()
                except (OSError, http.client.HTTPException) as error:
                    raise Stopped(watch.reason or f"no answer: {type(error).__name__}") from None
                if answer.status not in (200, 201):
                    raise Stopped(f"{method} {path.split('?')[0]} answered {answer.status}")
                done += 1
            yield done, watch.sample(f"after batch {batch}")
        link.close()
    return watch, work()


# --- Part B: the camera program ----------------------------------------------

def worker() -> int:
    """Sends pictures of the drawn clip through the real pipeline, without waiting."""
    sys.path.insert(0, str(ROOT / "edge"))
    from dataclasses import replace

    from avyukt_edge.camera import CameraConfig, VideoFileSource, replay
    from avyukt_edge.detection import YoloxDetector
    from avyukt_edge.node import NodeConfig, Pipeline
    from avyukt_edge.visibility import VisibilityReference
    psutil.Process().nice(
        psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 5)  # others come first
    config = NodeConfig.load(WORK / "node.json")
    events = {}

    def publish(event):
        name = f"{event['event_type']} {event['validation_state']}"
        events[name] = events.get(name, 0) + 1

    pipeline = Pipeline(
        config, publish,
        YoloxDetector(config.model, min_score=0.35, runtime=config.detector_runtime),
        VisibilityReference.load(config.visibility_reference))
    print(json.dumps({"ready": True}), flush=True)
    began, start = time.monotonic(), datetime.now(timezone.utc)
    total, done, passes, offset = BATCHES * PICTURES_PER_BATCH, 0, 0, 0.0
    while done < total:
        passes += 1
        last = offset
        for frame, health in replay(VideoFileSource(ROOT / "clips" / "demo.avi"),
                                    CameraConfig(sample_fps=config.sample_fps)):
            # Each pass is later than the one before and looks like a new connection.
            last = offset + frame.timestamp
            pipeline.process(replace(
                frame, seq=done, timestamp=last, connection_id=passes,
                received_at=start + timedelta(seconds=last)), health)
            done += 1
            if done % PICTURES_PER_BATCH == 0:
                print(json.dumps({"done": done, "passes": passes, "video_s": round(last),
                                  "events": events, "ms": pipeline.latency_ms()}), flush=True)
                time.sleep(0.5)  # so that the memory is read between two batches
            if done == total:
                return 0
            if time.monotonic() - began > MAX_SECONDS["b"]:
                return 1
        if last == offset:
            print(json.dumps({"error": "the clip has no pictures"}), flush=True)
            return 1
        offset = last + 1.0
    return 0


def part_b(port, started):
    run_demo.WORK = WORK
    run_demo.prepare(f"http://127.0.0.1:{port}")  # settings only; nothing listens there
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "worker"], cwd=ROOT,
        stdout=subprocess.PIPE, text=True, env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"})
    started.append(process)
    if not json.loads(process.stdout.readline() or "{}").get("ready"):
        raise Stopped("the camera program did not start")
    watch = Watch(process, "b")

    def work():
        watch.sample("before batch 1")
        for batch in range(1, BATCHES + 1):
            line = process.stdout.readline()  # ends when the process ends
            told = json.loads(line) if line else {}
            if "done" not in told:
                raise Stopped(watch.reason or told.get("error") or "the camera program ended")
            yield told["done"], watch.sample(f"after batch {batch}") | {"worker": told}
            if batch < BATCHES:
                watch.sample(f"before batch {batch + 1}")
    return watch, work()


# --- Both --------------------------------------------------------------------

def judge(after):
    """Growth from the end of the warm-up to the end, in MB of private memory."""
    grown = round(after[-1]["private_mb"] - after[WARM_UP_BATCHES - 1]["private_mb"], 2)
    return grown, "NO CLEAR GROWTH" if grown < CLEAR_GROWTH_MB else "GROWTH SEEN"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("part", choices=("a", "b", "worker"), help="a: backend, b: camera program")
    parser.add_argument("--port", type=int, default=8195)
    args = parser.parse_args()
    if args.part == "worker":
        return worker()
    file = RESULTS / f"phase7-memory-{args.part}.json"
    if file.exists():
        parser.error(f"{file.name} exists; this part is run only once")
    before = psutil.virtual_memory().percent
    if before >= START_BELOW_PERCENT:
        print(f"NOT STARTED  memory is {before} % full, limit for starting "
              f"{START_BELOW_PERCENT} %")
        return 2
    WORK.mkdir(parents=True, exist_ok=True)
    unit, size = (("requests", REQUESTS_PER_BATCH) if args.part == "a"
                  else ("pictures", PICTURES_PER_BATCH))
    print(f"Part {args.part.upper()}: {BATCHES} batches of {size} {unit}; "
          f"memory {before} % full at the start", flush=True)
    started, watch, after, done, stopped = [], None, [], 0, None
    begun_at, begun = datetime.now(timezone.utc), time.monotonic()
    work_begun = begun
    try:
        watch, work = (part_a if args.part == "a" else part_b)(args.port, started)
        work_begun = time.monotonic()
        for done, entry in work:
            after.append(entry)
            print(f"{entry['label']:>15}: {done:5} {unit}, {entry['at_s']:6.1f} s, private "
                  f"{entry['private_mb']:7.2f} MB, in RAM {entry['in_ram_mb']:7.2f} MB, "
                  f"computer {entry['system_percent']} %", flush=True)
    except (Stopped, KeyboardInterrupt, SystemExit) as reason:
        stopped = str(reason) or type(reason).__name__
    finally:
        seconds = round(time.monotonic() - work_begun, 1)
        if watch:
            watch.finish()
        for process in started:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)
    complete = stopped is None and done == BATCHES * size
    grown, verdict = judge(after) if complete else (None, "NOT COMPLETED")
    samples = watch.samples if watch else []
    RESULTS.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({
        "part": args.part, "started_utc": begun_at.isoformat(timespec="seconds"),
        "work_seconds": seconds, "total_seconds": round(time.monotonic() - begun, 1),
        "planned": BATCHES * size, "done": done, "unit": unit, "stopped": stopped,
        "verdict": verdict, "grown_mb_after_warm_up": grown,
        "limits": {"system_percent": MAX_SYSTEM_PERCENT, "process_mb": MAX_PROCESS_MB,
                   "seconds": MAX_SECONDS[args.part]},
        "highest_system_percent": max((s["system_percent"] for s in samples), default=before),
        "after_batches": after, "samples": samples}, indent=1) + "\n", encoding="utf-8")
    print(f"{verdict}  {done} of {BATCHES * size} {unit} in {seconds} s, stopped early: {stopped}, "
          f"growth after warm-up: {grown} MB")
    print("This does not replace the 30-minute memory run, which is still NOT COMPLETED.")
    return 0 if verdict == "NO CLEAR GROWTH" else 1


if __name__ == "__main__":
    sys.exit(main())
