"""Events must survive power cuts, long offline periods and a damaged file."""

import logging
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from avyukt_edge.publisher import Publisher
from avyukt_edge.queue import EventQueue

NOW = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)


def event(event_id, ttl=600, now=NOW, **extra):
    return {"event_id": event_id, "expires_at": (now + timedelta(seconds=ttl)).isoformat()} | extra


def ids(queue):
    found = []
    while item := queue.next():
        found.append(item[1]["event_id"])
        queue.remove(item[0])
    return found


def test_events_are_still_there_after_reopening(tmp_path):
    first = EventQueue(tmp_path / "q.db")
    for name in "abc":
        first.put(event(name), NOW)
    first.remove(first.next()[0])
    first.close()
    assert ids(EventQueue(tmp_path / "q.db")) == ["b", "c"]


def test_newer_version_replaces_the_waiting_one(tmp_path):
    queue = EventQueue(tmp_path / "q.db")
    queue.put(event("a", v=1), NOW)
    key, _ = queue.next()
    queue.put(event("a", v=2), NOW)
    queue.remove(key)  # the old version was being sent when the new one arrived
    assert len(queue) == 1 and queue.next()[1]["v"] == 2


def test_full_queue_drops_expired_events_before_old_ones(tmp_path):
    queue = EventQueue(tmp_path / "q.db", max_events=3)
    assert queue.put(event("old"), NOW) == []
    queue.put(event("expired", ttl=5), NOW)
    queue.put(event("new"), NOW)
    later = NOW + timedelta(seconds=10)
    assert queue.put(event("x"), later) == [("expired", "EXPIRED")]
    assert queue.put(event("y"), later) == [("old", "QUEUE_FULL")]
    assert ids(queue) == ["new", "x", "y"]


@pytest.mark.parametrize("content", [b"this is not a database" * 100, b"\0" * 5000])
def test_damaged_file_is_set_aside(tmp_path, content):
    path = tmp_path / "q.db"
    path.write_bytes(content)
    queue = EventQueue(path)
    assert queue.problem == "QUEUE_FILE_DAMAGED"
    queue.put(event("a"), NOW)
    assert len(queue) == 1
    [kept] = tmp_path.glob("q.db.damaged-*")
    assert kept.read_bytes() == content


def test_damage_in_the_middle_of_the_file_is_noticed(tmp_path):
    path = tmp_path / "q.db"
    queue = EventQueue(path)
    for i in range(300):
        queue.put(event(f"e{i}", text="x" * 100), NOW)
    queue.close()
    data = bytearray(path.read_bytes())
    data[8192:20000] = b"\xff" * (20000 - 8192)
    path.write_bytes(data)
    assert EventQueue(path).problem == "QUEUE_FILE_DAMAGED"


def test_unusable_folder_still_lets_the_node_run(tmp_path):
    queue = EventQueue(tmp_path / "missing" / "q.db")
    assert queue.problem == "QUEUE_FILE_UNUSABLE"
    queue.put(event("a"), NOW)
    assert ids(queue) == ["a"]


def test_full_disk_continues_in_memory_without_losing_events(tmp_path):
    queue = EventQueue(tmp_path / "q.db")
    queue.put(event("before"), NOW)
    # SQLite's own limit gives the same error as a disk without free space.
    pages = queue._db.execute("PRAGMA page_count").fetchone()[0]
    queue._db.execute(f"PRAGMA max_page_count = {pages}")
    queue.put(event("big", text="x" * 50_000), NOW)
    assert queue.problem == "QUEUE_FILE_UNUSABLE"
    assert ids(queue) == ["before", "big"]


WRITER = """
import sys, os
from datetime import datetime, timedelta, timezone
from avyukt_edge.queue import EventQueue
queue, now = EventQueue(sys.argv[1]), datetime.now(timezone.utc)
for i in range(500):
    ttl = 600 if i % 10 else 0
    queue.put({"event_id": f"e{i}", "expires_at": (now + timedelta(seconds=ttl)).isoformat()}, now)
print("ready", flush=True)
sys.stdin.read()
"""


def test_500_events_survive_a_killed_process(tmp_path, caplog):
    path = tmp_path / "q.db"
    writer = subprocess.Popen(
        [sys.executable, "-c", WRITER, str(path)], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, cwd=Path(__file__).resolve().parents[1])
    assert writer.stdout.readline().strip() == b"ready"
    writer.kill()
    writer.communicate()

    received = []

    def transport(_, payload):
        if "event_id" in payload:
            received.append(payload["event_id"])
        return 201

    publisher = Publisher(transport, dict, queue=EventQueue(path))
    assert publisher.pending == 500
    with caplog.at_level(logging.WARNING):
        publisher.start()
        wait_for(lambda: publisher.pending == 0)
        publisher.stop()
    assert len(received) == len(set(received)) == 450
    assert publisher.discarded == 50
    dropped = [r for r in caplog.records if getattr(r, "reason", "") == "EXPIRED"]
    assert len({r.event_id for r in dropped}) == 50


def wait_for(condition, seconds=20):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.01)


def fresh(event_id, **extra):
    return event(event_id, now=datetime.now(timezone.utc), **extra)


@pytest.mark.parametrize("status", [401, 403])
def test_wrong_key_keeps_events_until_it_is_corrected(status):
    fixed, received = threading.Event(), []

    def transport(_, payload):
        if not fixed.is_set():
            return status
        received.append(payload.get("event_id"))
        return 201

    publisher = Publisher(transport, dict, backoff_s=0.02, max_backoff_s=0.05)
    publisher.publish(fresh("a"))
    publisher.start()
    wait_for(lambda: publisher.failures >= 2)
    assert (publisher.pending, publisher.rejected) == (1, 0)
    fixed.set()
    wait_for(lambda: publisher.pending == 0)
    publisher.stop()
    assert "a" in received


def test_every_dropped_event_is_logged_with_a_reason(caplog):
    publisher = Publisher(lambda *_: 422, dict, queue=EventQueue(max_events=2))
    for name in "abc":
        publisher.publish(fresh(name))
    publisher.start()
    wait_for(lambda: publisher.pending == 0)
    publisher.stop()
    reasons = {r.event_id: r.reason for r in caplog.records if hasattr(r, "event_id")}
    assert reasons == {"a": "QUEUE_FULL", "b": "REFUSED_422", "c": "REFUSED_422"}
    assert (publisher.discarded, publisher.rejected) == (1, 2)


def test_stopping_offline_leaves_the_events_on_disk(tmp_path):
    def offline(*_):
        raise OSError("offline")

    publisher = Publisher(offline, dict, queue=EventQueue(tmp_path / "q.db"))
    publisher.start()
    publisher.publish(fresh("a"))
    publisher.stop(flush_s=0.1)
    assert ids(EventQueue(tmp_path / "q.db")) == ["a"]


def test_publisher_knows_whether_the_backend_answers():
    answer = [OSError("offline")]

    def transport(*_):
        if isinstance(answer[0], Exception):
            raise answer[0]
        return answer[0]

    publisher = Publisher(transport, dict, heartbeat_s=0.02, backoff_s=0.02, max_backoff_s=0.05)
    assert publisher.reachable is None
    publisher.start()
    wait_for(lambda: publisher.reachable is False)
    answer[0] = 200
    wait_for(lambda: publisher.reachable is True)
    publisher.stop()


@pytest.mark.parametrize("damage", ["{broken", "null", "[]", '{"event_id": "x"}',
                                    '{"event_id": "x", "expires_at": "soon"}'])
def test_one_unreadable_event_does_not_block_the_others(tmp_path, caplog, damage):
    path = tmp_path / "q.db"
    queue = EventQueue(path)
    for name in ("bad", "good"):
        queue.put(event(name), NOW)
    queue.close()
    with sqlite3.connect(path) as db:
        db.execute("UPDATE queue SET event = ? WHERE event_id = 'bad'", (damage,))
    db.close()
    queue = EventQueue(path)
    assert queue.next()[1]["event_id"] == "good"
    assert (len(queue), queue.problem) == (1, "QUEUE_FILE_DAMAGED")
    assert "bad" in str([vars(r) for r in caplog.records])
    queue.close()
