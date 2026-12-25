"""Edge and backend together: the real sender, real HTTP and the real API, on both databases.

Events are made up. Nothing here says how well hazards are detected.
"""

import logging
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import uvicorn
from bad_network import BadNetwork
from fastapi.testclient import TestClient

from avyukt_backend.app import Settings, create_app
from avyukt_edge.events import event_payload
from avyukt_edge.health_events import HealthReporter
from avyukt_edge.publisher import HttpTransport, Publisher
from avyukt_edge.queue import EventQueue

EDGE = Path(__file__).resolve().parents[1] / "edge"
KEY, ADMIN = "bike-key-000000000001", "admin-token-00000001"
NODE = {"node_id": "BIKE", "camera_id": "phone", "latitude": 22.5, "longitude": 88.3,
        "road_direction_deg": 0, "simulated": True}


def utcnow():
    return datetime.now(timezone.utc)


def make_event(now=None, ttl=600, state="CONFIRMED", event_id=None, **changes):
    now = now or utcnow()
    return event_payload(
        NODE, "stationary_obstruction", state, 0.8, now, now + timedelta(seconds=ttl), "test",
        event_id, source_type="mobile_camera", object_label="car", lane_occupied=True) | changes


def make_heartbeat():
    return {"schema_version": "2.0", "node_id": "BIKE", "mode": "mobile", "latitude": None,
            "longitude": None, "software_version": "t", "sent_at": utcnow().isoformat(),
            "camera_state": "ONLINE"}


def wait_for(condition, seconds=12):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.01)


class LiveBackend:
    """The API on a real port. It can be stopped and started again."""

    def __init__(self, database, clock=time.time):
        self.settings = Settings({"BIKE": KEY}, ADMIN, database, node_requests_per_minute=100_000)
        self.clock, self.port = clock, 0
        self.start()

    def start(self):
        app = create_app(self.settings, self.clock)
        self._server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=self.port, log_level="error", access_log=False))
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        wait_for(lambda: self._server.started)
        self.port = self._server.servers[0].sockets[0].getsockname()[1]

    def stop(self):
        self._server.should_exit = True
        self._thread.join(timeout=10)
        assert not self._thread.is_alive()

    def get(self, path):
        with TestClient(create_app(self.settings, self.clock)) as client:
            return client.get(path, headers={"Authorization": f"Bearer {ADMIN}"}).json()

    def events(self):
        return self.get("/api/v1/events")["events"]

    def stored_ids(self):
        """Every row, not only the latest 100 the API lists."""
        if self.settings.database.startswith("postgres"):
            import psycopg
            with psycopg.connect(self.settings.database) as db:
                return [i for [i] in db.execute("SELECT event_id FROM hazard_events")]
        import sqlite3
        db = sqlite3.connect(self.settings.database)
        try:
            return [i for [i] in db.execute("SELECT event_id FROM events")]
        finally:
            db.close()

    def alerts(self, **changes):
        rider = {"latitude": 22.496, "longitude": 88.3, "accuracy_m": 8, "heading_deg": 0,
                 "speed_mps": 14} | changes
        with TestClient(create_app(self.settings, self.clock)) as client:
            answer = client.post("/api/v1/events/nearby", json=rider)
        return [e["event_id"] for e in answer.json()["events"] if e["alert"]]


@pytest.fixture
def backend(database):
    live = LiveBackend(database)
    yield live
    live.stop()


@pytest.fixture
def network(backend):
    connection = BadNetwork(backend.port)
    yield connection
    connection.close()


@pytest.fixture
def sender(network):
    """Makes publishers and stops them at the end."""
    made = []

    def make(queue=None, key=KEY, heartbeat_s=60, **options):
        publisher = Publisher(
            HttpTransport(network.url, key, timeout_s=0.5), make_heartbeat,
            heartbeat_s=heartbeat_s, backoff_s=0.02, max_backoff_s=0.1, queue=queue, **options)
        publisher.start()
        made.append(publisher)
        return publisher

    yield make
    for publisher in made:
        publisher.stop(flush_s=0)


# --- Normal delivery ---------------------------------------------------------

def test_event_reaches_the_rider_behind_but_not_the_opposite_one(backend, sender):
    event = make_event()
    publisher = sender()
    publisher.publish(event)
    wait_for(lambda: publisher.pending == 0)
    assert backend.alerts() == [event["event_id"]]
    assert backend.alerts(latitude=22.504, heading_deg=180) == []
    [node] = backend.get("/api/v1/nodes")["nodes"]
    assert node["online"] and node["camera_state"] == "ONLINE"


def test_order_and_times_survive_the_journey(backend, sender):
    start = utcnow() - timedelta(seconds=100)
    sent = [make_event(start + timedelta(seconds=i)) for i in range(20)]
    publisher = sender()
    for event in sent:
        publisher.publish(event)
    wait_for(lambda: publisher.pending == 0)
    stored = backend.events()[::-1]  # the API lists the latest arrival first
    assert [e["event_id"] for e in stored] == [e["event_id"] for e in sent]
    for before, after in zip(sent, stored, strict=True):
        for name in ("observed_at", "expires_at"):
            assert datetime.fromisoformat(after[name]) == datetime.fromisoformat(before[name])
        assert after["first_observed_at"] == after["observed_at"] < after["received_at"]


# --- Bad networks ------------------------------------------------------------

@pytest.mark.parametrize("mode", [
    "refuse", "silent", "lose_answer", "garbage", "portal", "redirect", "stranger"])
def test_no_event_is_lost_or_doubled_by_a_bad_network(backend, network, sender, mode):
    network.mode = mode
    publisher = sender()
    sent = [make_event() for _ in range(5)]
    for event in sent:
        publisher.publish(event)
    wait_for(lambda: publisher.failures >= 2)
    assert publisher.pending == 5 and publisher.reachable is False
    network.mode = "ok"
    wait_for(lambda: publisher.pending == 0)
    assert sorted(backend.stored_ids()) == sorted(e["event_id"] for e in sent)
    assert (publisher.rejected, publisher.discarded) == (0, 0)


def test_the_node_key_is_not_sent_to_another_address(network, sender):
    seen = []

    class Other(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_):
            pass

    other = HTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    network.redirect_to = f"http://127.0.0.1:{other.server_port}/"
    network.mode = "redirect"
    publisher = sender()
    publisher.publish(make_event())
    wait_for(lambda: network.requests >= 3)
    other.shutdown()
    other.server_close()
    assert seen == [] and publisher.pending == 1


class SharedClock:
    """The same time for node and backend, moved by the test."""

    def __init__(self):
        self.now = utcnow()

    def __call__(self):
        return self.now


@pytest.mark.parametrize("cut_s", [10, 120, 600])
def test_after_a_network_cut_every_event_is_delivered_or_recorded_as_expired(
        database, caplog, cut_s):
    """The clock is moved by hand, so that ten minutes need not be waited for."""
    clock = SharedClock()
    backend = LiveBackend(database, lambda: clock.now.timestamp())
    network = BadNetwork(backend.port, "refuse")
    publisher = Publisher(HttpTransport(network.url, KEY, 2), make_heartbeat, heartbeat_s=60,
                          backoff_s=0.02, max_backoff_s=0.05, clock=clock)
    publisher.start()
    try:
        with caplog.at_level(logging.WARNING):
            sent = []
            for second in range(0, cut_s, 5):  # short- and long-lived events in turn
                sent.append(make_event(clock.now, ttl=600 if second % 10 else 60))
                publisher.publish(sent[-1])
                clock.now += timedelta(seconds=5)
            network.mode = "ok"
            wait_for(lambda: publisher.pending == 0)
        expired = {r.event_id for r in caplog.records if getattr(r, "reason", "") == "EXPIRED"}
        stored = backend.stored_ids()
        assert len(stored) == len(set(stored))
        assert set(stored) | expired == {e["event_id"] for e in sent}
        assert expired == {e["event_id"] for e in sent
                           if datetime.fromisoformat(e["expires_at"]) <= clock.now}
        assert publisher.rejected == 0
    finally:
        publisher.stop(flush_s=0)
        network.close()
        backend.stop()


# --- Restarts ----------------------------------------------------------------

def test_backend_restart_during_sending_loses_nothing(backend, network, sender):
    publisher = sender()
    sent = [make_event() for _ in range(150)]
    for event in sent:
        publisher.publish(event)
    for left in (110, 60):
        wait_for(lambda left=left: publisher.pending <= left)
        backend.stop()
        assert publisher.pending > 0
        backend.start()
    wait_for(lambda: publisher.pending == 0)
    assert sorted(backend.stored_ids()) == sorted(e["event_id"] for e in sent)
    assert (publisher.rejected, publisher.discarded) == (0, 0)


def test_lost_database_connections_during_sending_lose_nothing(empty_postgres):
    import psycopg
    backend = LiveBackend(empty_postgres)
    publisher = Publisher(HttpTransport(f"http://127.0.0.1:{backend.port}", KEY), make_heartbeat,
                          backoff_s=0.02, max_backoff_s=0.05)
    publisher.start()
    try:
        sent = [make_event() for _ in range(150)]
        for event in sent:
            publisher.publish(event)
        cuts = 0
        with psycopg.connect(empty_postgres, autocommit=True) as db:
            # Not without end: on a slow computer nothing would get through between two cuts,
            # and after ten minutes the events rightly expire.
            while publisher.pending:
                if cuts < 60:
                    cuts += db.execute(
                        "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
                        "WHERE datname = current_database() AND pid <> pg_backend_pid()"
                    ).fetchone()[0]
                time.sleep(0.05)
        assert cuts >= 3
        assert publisher.discarded == 0
        assert sorted(backend.stored_ids()) == sorted(e["event_id"] for e in sent)
        assert publisher.rejected == 0
    finally:
        publisher.stop(flush_s=0)
        backend.stop()


NODE_PROGRAM = """
import sys, time
from avyukt_edge.publisher import HttpTransport, Publisher
from avyukt_edge.queue import EventQueue
publisher = Publisher(HttpTransport(sys.argv[1], sys.argv[2]), dict, queue=EventQueue(sys.argv[3]))
publisher.start()
time.sleep(60)
"""


def test_node_killed_while_sending_loses_nothing(backend, network, sender, tmp_path):
    path = tmp_path / "queue.db"
    queue = EventQueue(path)
    sent = [make_event() for _ in range(150)]
    for event in sent:
        queue.put(event, utcnow())
    queue.close()
    for goal in (20, 60):
        node = subprocess.Popen(
            [sys.executable, "-c", NODE_PROGRAM, network.url, KEY, str(path)], cwd=EDGE,
            stderr=subprocess.DEVNULL)
        wait_for(lambda goal=goal: len(backend.stored_ids()) >= goal)
        node.kill()
        node.wait()
    assert len(backend.stored_ids()) < 150  # it really was interrupted
    publisher = sender(EventQueue(path))
    wait_for(lambda: publisher.pending == 0)
    assert sorted(backend.stored_ids()) == sorted(e["event_id"] for e in sent)


# --- Refused and stuck events ------------------------------------------------

@pytest.mark.parametrize("bad, reason", [
    ({"latitude": 95}, "INVALID_PAYLOAD"), ({"confidence": float("nan")}, "INVALID_PAYLOAD"),
    ({"surprise": 1}, "INVALID_PAYLOAD"), ({"observed_at": "yesterday"}, "INVALID_PAYLOAD"),
    ({"node_id": "OTHER"}, None),
    ({"evidence": {"x" * 80 + str(i): "y" * 80 for i in range(200)}}, "PAYLOAD_TOO_LARGE"),
])
def test_refused_event_does_not_block_the_next_one(backend, sender, caplog, bad, reason):
    good = make_event()
    with caplog.at_level(logging.WARNING):
        publisher = sender()
        publisher.publish(make_event() | bad)
        publisher.publish(good)
        if reason is None:  # sent with the wrong name: kept, as with a wrong key
            wait_for(lambda: publisher.failures >= 2)
            assert publisher.pending == 2
            return
        wait_for(lambda: publisher.pending == 0)
    assert backend.stored_ids() == [good["event_id"]] and publisher.rejected == 1
    # Without the clock's own digits, which can look like a position by chance.
    clock = {"created", "msecs", "relativeCreated"}
    text = " ".join(str({k: v for k, v in r.__dict__.items() if k not in clock})
                    for r in caplog.records)
    assert reason in text  # an operator can see why
    assert "22.5" not in text and "88.3" not in text and KEY not in text


def test_a_stuck_event_does_not_silence_the_heartbeat():
    beats = []

    def transport(path, _):
        if path.endswith("/heartbeat"):
            beats.append(path)
            return 200
        return 503

    publisher = Publisher(transport, dict, heartbeat_s=0.05, backoff_s=0.02, max_backoff_s=0.05)
    publisher.publish(make_event())
    publisher.start()
    wait_for(lambda: len(beats) >= 4, 5)
    publisher.stop(flush_s=0)


def test_sender_survives_an_unexpected_error():
    calls = []

    def heartbeat():
        calls.append(1)
        raise RuntimeError("sensor library failed")

    sent = []
    publisher = Publisher(lambda path, body: sent.append(path) or 200, heartbeat,
                          heartbeat_s=0.02, backoff_s=0.02, max_backoff_s=0.05)
    publisher.start()
    wait_for(lambda: len(calls) >= 2, 5)
    publisher.publish(make_event())
    wait_for(lambda: publisher.pending == 0, 5)
    publisher.stop()
    assert "/api/v1/events" in sent


# --- Clocks, repeats and history ---------------------------------------------

def test_node_clock_slightly_ahead_delays_events_but_does_not_lose_them(backend, sender):
    publisher = sender()
    event = make_event(utcnow() + timedelta(seconds=11.5))  # 10 s is allowed
    publisher.publish(event)
    wait_for(lambda: publisher.failures >= 1)
    assert (publisher.pending, publisher.rejected) == (1, 0)
    wait_for(lambda: publisher.pending == 0)
    assert backend.stored_ids() == [event["event_id"]]


def test_operators_can_see_a_wrong_node_clock(backend):
    transport = HttpTransport(f"http://127.0.0.1:{backend.port}", KEY)
    late = make_heartbeat() | {"sent_at": (utcnow() - timedelta(seconds=300)).isoformat()}
    assert transport("/api/v1/nodes/heartbeat", late) == 200
    [node] = backend.get("/api/v1/nodes")["nodes"]
    assert node["clock_offset_s"] == pytest.approx(-300, abs=2)


def test_repeats_and_old_versions_change_nothing(backend, network):
    transport = HttpTransport(network.url, KEY)
    start, name = utcnow() - timedelta(seconds=60), str(uuid.uuid4())
    versions = [make_event(start + timedelta(seconds=s), state=state, event_id=name)
                for s, state in ((0, "CANDIDATE"), (20, "CONFIRMED"), (40, "CLEARED"))]
    for index in (0, 0, 1, 0, 1, 2, 1, 0, 2):  # as repeats and overtaking would mix them
        assert transport("/api/v1/events", versions[index]) in (200, 201)
    [stored] = backend.events()
    assert [s["state"] for s in stored["history"]] == ["CANDIDATE", "CONFIRMED", "CLEARED"]
    assert (stored["state"], backend.alerts()) == ("CLEARED", [])
    times = [stored["first_observed_at"], stored["observed_at"], stored["received_at"]]
    assert times == sorted(times)


def test_history_of_a_late_event_never_runs_backwards(backend):
    transport = HttpTransport(f"http://127.0.0.1:{backend.port}", KEY)
    transport("/api/v1/events", make_event(utcnow() - timedelta(hours=1)))
    [stored] = backend.events()
    times = [step["at"] for step in stored["history"]]
    assert [s["state"] for s in stored["history"]] == ["CONFIRMED", "EXPIRED"]
    assert times == sorted(times)


def test_fault_during_an_outage_is_known_afterwards(backend, network, sender):
    network.mode = "refuse"
    publisher = sender()
    mobile = {"node_id": "BIKE", "camera_id": "phone", "simulated": True}
    reporter = HealthReporter(mobile, publisher.publish)
    start = utcnow() - timedelta(seconds=60)
    for second in range(40):
        fault = "CAMERA_FROZEN" if 5 <= second < 25 else None
        reporter.update("camera", fault, start + timedelta(seconds=second))
    network.mode = "ok"
    wait_for(lambda: publisher.pending == 0)
    [stored] = backend.events()
    assert (stored["health_state"], stored["state"], stored["evidence"]) == (
        "CAMERA_FROZEN", "CLEARED", {"lasted_s": 20})
    assert backend.alerts() == []


def test_after_a_long_outage_the_node_tries_again_within_ten_seconds(monkeypatch):
    """At 14 m/s a rider behind covers 140 m in that time."""
    pauses = []

    def offline(*_):
        raise OSError("offline")

    publisher = Publisher(offline, dict)
    monkeypatch.setattr("avyukt_edge.publisher.random.uniform", lambda *_: 1.0)

    def no_wait(condition, pause):
        pauses.append(pause)
        publisher._stopping = len(pauses) > 40

    monkeypatch.setattr(publisher._cond, "wait_for", no_wait)
    publisher._run()
    assert max(pauses) == 10
