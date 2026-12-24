"""Measure the backend on this computer, with fixed limits.

    python scripts/measure_performance.py                      # SQLite, under a minute
    python scripts/measure_performance.py --database postgresql://test:test@127.0.0.1:55432/test

Uses a temporary database with 20,000 made-up events and its own backend, whose rate
limits are raised so that they do not hide the speed. Each measurement ends after a
fixed number of requests or 60 seconds. Everything stops if the backend needs more than
500 MB, this computer's memory is over 90 % full, or more than 1 % of answers fail.
"""

import argparse
import http.client
import json
import os
import platform
import random
import secrets
import statistics
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psutil
from run_demo import ROOT, demo_database, python, wait_until_up

sys.path.insert(0, str(ROOT / "backend"))
EVENTS, LIVE, CROWD = 20_000, 2_000, 1_200
MAX_SECONDS, MAX_BACKEND_MB, MAX_MEMORY_PERCENT, MAX_FAILED = 60, 500, 90, 0.01
KEY, ADMIN = "AVYUKT_MEASURE_KEY", "AVYUKT_MEASURE_ADMIN"
QUIET, STREET, CROWDED = (10.0, 70.0), (22.0, 88.0), (24.0, 86.0)


class LimitReached(Exception):
    pass


def make_app():
    from avyukt_backend.app import Settings, create_app
    return create_app(Settings(
        {"NODE-01": os.environ[KEY]}, os.environ[ADMIN], os.environ["AVYUKT_DATABASE"],
        node_requests_per_minute=10 ** 6, rider_requests_per_minute=10 ** 6))


def event(place, state="CONFIRMED", ttl=600.0, age=0.0, direction=180):
    from avyukt_backend.schemas import EventIn
    now = time.time() - age
    stamp = [datetime.fromtimestamp(t, timezone.utc).isoformat() for t in (now, now, now + ttl)]
    return EventIn.model_validate({
        "schema_version": "2.0", "event_id": str(uuid.uuid4()), "node_id": "NODE-01",
        "event_type": "stationary_obstruction", "source_type": "roadside_camera",
        "severity": "HIGH", "latitude": place[0], "longitude": place[1],
        "location_quality": "ESTIMATED", "location_accuracy_m": 10,
        "road_direction_deg": direction, "confidence": 0.8, "validation_state": state,
        "detector_version": "measure", "simulated": True,
        "observed_at": stamp[0], "created_at": stamp[1], "expires_at": stamp[2]})


def fill(store):
    """Made-up events: some live and spread out, a street with five, one crowded place."""
    rng = random.Random(7)
    items = [event((rng.uniform(8, 9), rng.uniform(75, 80)),
                   "CONFIRMED" if i < LIVE else "CLEARED", age=0 if i < LIVE else 3600)
             for i in range(EVENTS - CROWD - 5)]
    # 40 m apart, so that they are different hazards and not reports of one.
    items += [event((STREET[0] - 0.002 - i * 0.00036, STREET[1])) for i in range(5)]
    # What one node can produce within the ten minutes that events may live.
    items += [event((CROWDED[0] - rng.uniform(0, .008), CROWDED[1] + rng.uniform(-.004, .004)),
                    direction=rng.uniform(0, 359)) for _ in range(CROWD)]
    _insert(store, items)


def _insert(store, items):
    """Straight into the tables; one request each would take minutes."""
    now = time.time()
    if hasattr(store, "_engine"):
        from avyukt_backend.postgres import _point, events, from_epoch, history
        with store._engine.begin() as db:
            for start in range(0, len(items), 500):
                rows = []
                for item in items[start:start + 500]:
                    values = item.stored() | {
                        "state": item.validation_state.value, "observed_at": item.observed_at,
                        "first_observed_at": item.observed_at, "expires_at": item.expires_at,
                        "received_at": from_epoch(now),
                        "position": _point(item.latitude, item.longitude)}
                    for name in ("schema_version", "validation_state", "created_at",
                                 "latitude", "longitude"):
                        del values[name]
                    rows.append(values)
                db.execute(events.insert().values(rows))
                db.execute(history.insert(), [
                    {"event_id": r["event_id"], "state": r["state"], "source": "NODE",
                     "at": r["observed_at"]} for r in rows])
        with store._engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            db.exec_driver_sql("ANALYZE")
        return
    from avyukt_backend.store import _insert as insert
    with store._db:
        for item in items:
            seen = item.observed_at.timestamp()
            values = item.stored() | {
                "state": item.validation_state.value, "evidence": "{}", "observed_at": seen,
                "first_observed_at": seen, "expires_at": item.expires_at.timestamp(),
                "received_at": now}
            for name in ("schema_version", "validation_state", "created_at"):
                del values[name]
            insert(store._db, "events", values)
            store._add_history(values["event_id"], values["state"], seen, "NODE")


def summary(name, times, failed, seconds, extra=None):
    times = sorted(times)
    at = lambda share: times[min(len(times) - 1, int(len(times) * share))] * 1000  # noqa: E731
    return {"name": name, "count": len(times), "failed": failed,
            "median_ms": round(statistics.median(times) * 1000, 1), "p95_ms": round(at(.95), 1),
            "max_ms": round(times[-1] * 1000, 1), "per_s": round(len(times) / seconds),
            **(extra or {})}


class Measure:
    def __init__(self, port, process):
        self.port, self.process, self.results = port, process, []
        self.peak_mb = 0

    def _guard(self):
        used = self.process.memory_info().rss / 1e6
        self.peak_mb = max(self.peak_mb, used)
        if used > MAX_BACKEND_MB or psutil.virtual_memory().percent > MAX_MEMORY_PERCENT:
            raise LimitReached(f"memory: backend {used:.0f} MB, "
                               f"computer {psutil.virtual_memory().percent} %")

    def run(self, name, count, callers, make, expect=(200, 201)):
        """make() returns (method, path, body, headers) for the next request."""
        assert count <= 1000 and callers <= 8
        self._guard()
        times, problems, stop = [], [], threading.Event()
        started = time.perf_counter()

        def caller(share):
            link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
            for _ in range(share):
                if stop.is_set() or time.perf_counter() - started > MAX_SECONDS:
                    break
                method, path, body, headers = make()
                data = None if body is None else json.dumps(body).encode()
                begin = time.perf_counter()
                try:
                    link.request(method, path, data,
                                 {"Content-Type": "application/json"} | headers)
                    answer = link.getresponse()
                    answer.read()
                    good = answer.status in expect
                except OSError:
                    good = False
                    link.close()
                times.append(time.perf_counter() - begin)
                if not good:
                    problems.append(1)
                    if len(problems) > max(1, count * MAX_FAILED):
                        stop.set()
            link.close()

        before = sum(self.process.cpu_times()[:2])
        threads = [threading.Thread(target=caller, args=(count // callers,))
                   for _ in range(callers)]
        for thread in threads:
            thread.start()
        while any(t.is_alive() for t in threads):
            time.sleep(0.1)
            try:
                self._guard()
            except LimitReached:
                stop.set()
                raise
        seconds = time.perf_counter() - started
        used = sum(self.process.cpu_times()[:2]) - before
        self.results.append(summary(name, times, len(problems), seconds, {
            "callers": callers, "cpu_percent": round(100 * used / seconds)}))
        if stop.is_set():
            raise LimitReached(f"{name}: too many failed answers")


def measure(port, process, key, admin):
    m = Measure(port, process)
    node, operator = ({"Authorization": f"Bearer {k}"} for k in (key, admin))

    def rider(place):
        body = {"latitude": place[0] + .002, "longitude": place[1], "accuracy_m": 8,
                "heading_deg": 180, "speed_mps": 14}
        return lambda: ("POST", "/api/v1/events/nearby", body, {})

    def new_event():
        return ("POST", "/api/v1/events", event((9.5, 77.0)).model_dump(mode="json"), node)

    def beat():
        return ("POST", "/api/v1/nodes/heartbeat", {
            "schema_version": "2.0", "node_id": "NODE-01", "latitude": 22.0, "longitude": 88.0,
            "software_version": "measure", "camera_state": "ONLINE",
            "sent_at": datetime.now(timezone.utc).isoformat()}, node)

    m.run("warm-up (not counted)", 50, 1, rider(QUIET))
    m.results.clear()
    m.run("rider search, nothing near", 500, 1, rider(QUIET))
    m.run("rider search, 5 hazards", 500, 1, rider(STREET))
    m.run("rider search, 5 hazards, 8 at once", 1000, 8, rider(STREET))
    m.run(f"rider search, {CROWD} hazards in one place", 20, 1, rider(CROWDED))
    m.run("new event", 300, 1, new_event)
    m.run("new event, 8 at once", 800, 8, new_event)
    m.run("heartbeat", 300, 1, beat)
    m.run("dashboard: nodes", 200, 1, lambda: ("GET", "/api/v1/nodes", None, operator))
    for status in ("active", "closed"):
        path = f"/api/v1/events?status={status}"
        m.run(f"dashboard: 100 {status} events", 100, 1,
              lambda path=path: ("GET", path, None, operator))
    return m


def database_only(store):
    """The searches alone, without HTTP."""
    results = []
    for name, place, count in (("quiet place", QUIET, 300), ("street", STREET, 300),
                               ("crowded place", CROWDED, 20)):
        times = []
        for _ in range(count):
            begin = time.perf_counter()
            store.live_events_near(*place, 1200, time.time())
            times.append(time.perf_counter() - begin)
        results.append(summary(f"database search, {name}", times, 0, sum(times)))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8180)
    parser.add_argument("--database", help="PostgreSQL server to use instead of a SQLite file")
    parser.add_argument("--json", type=Path, help="also write the results to this file")
    args = parser.parse_args()
    from avyukt_backend.storage import open_storage
    key, admin = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        with demo_database(args.database, Path(folder) / "m.db") as database:
            store = open_storage(database)
            fill(store)
            direct = database_only(store)
            store.close()
            backend = python(
                "-m", "uvicorn", "--factory", "measure_performance:make_app", "--port",
                str(args.port), "--no-access-log", "--log-level", "warning", cwd="scripts",
                PYTHONPATH=str(ROOT / "backend"),
                AVYUKT_DATABASE=database, **{KEY: key, ADMIN: admin})
            stopped = None
            try:
                wait_until_up(f"http://127.0.0.1:{args.port}", backend)
                process = psutil.Process(backend.pid)
                # On Windows a virtual environment starts the real program as a child.
                process = next(iter(process.children(recursive=True)), process)
                idle = process.memory_info().rss / 1e6
                try:
                    m = measure(args.port, process, key, admin)
                except LimitReached as reason:
                    stopped = str(reason)
                    print(f"STOPPED  {reason}")
                    return 1
            finally:
                backend.terminate()
                backend.wait(timeout=10)
    print(f"Laptop: {platform.system()}, {psutil.cpu_count()} logical processors, "
          f"Python {platform.python_version()}, "
          f"{'PostgreSQL' if args.database else 'SQLite'}, {EVENTS} events ({LIVE} live)")
    print(f"Backend memory: {idle:.0f} MB idle, {m.peak_mb:.0f} MB at most\n")
    print("| Measurement | Requests | Failed | Median ms | P95 ms | Max ms | Per second | CPU % |")
    print("|---|---|---|---|---|---|---|---|")
    for r in direct + m.results:
        print(f"| {r['name']} | {r['count']} | {r['failed']} | {r['median_ms']} | {r['p95_ms']} "
              f"| {r['max_ms']} | {r['per_s']} | {r.get('cpu_percent', '')} |")
    if args.json:
        args.json.write_text(json.dumps(
            {"results": direct + m.results, "stopped": stopped,
             "idle_mb": round(idle), "peak_mb": round(m.peak_mb)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
