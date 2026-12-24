"""What only PostgreSQL does: migrations, spatial index, concurrency, outages."""

import io
import json
import logging
import re
import threading
import time
import uuid
from datetime import timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_api import (  # noqa: F401
    ADMIN, ADMIN_AUTH, AUTH, KEY, START, Clock, Settings, clock, code, nearby, send,
)
from test_schema_v2 import event2

from avyukt_backend import database as db_tools
from avyukt_backend.app import create_app
from avyukt_backend.logs import JsonFormatter
from avyukt_backend.matching import MatchingConfig, match
from avyukt_backend.postgres import PostgresStore
from avyukt_backend.schemas import EventIn, RiderPosition
from avyukt_backend.store import Store

psycopg = pytest.importorskip("psycopg")
NOW = START.timestamp()


def tables(url):
    with psycopg.connect(url) as db:
        return {r[0] for r in db.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}


OURS = {"hazard_events", "event_history", "nodes", "node_keys"}


def test_migrations_run_up_down_and_up_again(empty_postgres):
    try:
        for _ in range(2):
            db_tools.downgrade(empty_postgres)
            assert not OURS & tables(empty_postgres)
            db_tools.upgrade(empty_postgres)
            assert OURS <= tables(empty_postgres)
    finally:
        db_tools.upgrade(empty_postgres)


def test_missing_migration_is_reported_as_not_ready(empty_postgres, clock):
    settings = Settings({"NODE-01": KEY}, ADMIN, empty_postgres)
    db_tools.downgrade(empty_postgres)
    try:
        with TestClient(create_app(settings, clock)) as client:
            assert client.get("/api/v1/health/live").status_code == 200
            assert code(client.get("/api/v1/health/ready")) == (503, "DATABASE_UNAVAILABLE")
    finally:
        db_tools.upgrade(empty_postgres)


def make(rng, latitude, longitude, **changes):
    return EventIn.model_validate(event2(
        event_id=str(uuid.UUID(bytes=rng.bytes(16))), latitude=latitude, longitude=longitude,
        road_direction_deg=float(rng.uniform(0, 360)), ttl=600) | changes)


def test_both_databases_find_the_same_events(empty_postgres, tmp_path):
    rng = np.random.default_rng(5)
    stores = [Store(tmp_path / "s.db"), PostgresStore(empty_postgres)]
    for _ in range(300):
        event = make(rng, 22.5 + rng.uniform(-.03, .03), 88.3 + rng.uniform(-.03, .03),
                     location_accuracy_m=float(rng.uniform(1, 60)))
        for store in stores:
            store.save_event(event, NOW)
    found_any = 0
    for _ in range(300):
        rider = RiderPosition(
            latitude=22.5 + rng.uniform(-.03, .03), longitude=88.3 + rng.uniform(-.03, .03),
            accuracy_m=float(rng.uniform(1, 100)), heading_deg=float(rng.uniform(0, 360)),
            speed_mps=float(rng.uniform(0, 20)))
        answers = [
            {(e["event_id"], m) for e in store.live_events_near(
                rider.latitude, rider.longitude, 1400, NOW)
             if (m := match(rider, e, MatchingConfig()))} for store in stores]
        assert answers[0] == answers[1]
        found_any += bool(answers[0])
    assert found_any > 100
    for store in stores:
        store.close()


def test_search_works_across_the_date_line(empty_postgres):
    store = PostgresStore(empty_postgres)
    store.save_event(make(np.random.default_rng(1), 0, 179.9995), NOW)
    assert len(store.live_events_near(0, -179.9995, 500, NOW)) == 1
    store.close()


def test_spatial_index_is_used_with_100000_events(empty_postgres):
    with psycopg.connect(empty_postgres, autocommit=True) as db:
        db.execute("""
            INSERT INTO hazard_events (event_id, node_id, event_type, source_type, severity,
                state, position, location_quality, affects_all_directions, confidence,
                detector_version, first_observed_at, observed_at, expires_at, received_at)
            SELECT gen_random_uuid()::text, 'N', 'stationary_obstruction', 'mobile_camera', 'HIGH',
                'CONFIRMED', ST_MakePoint(70 + random() * 20, 8 + random() * 25)::geography,
                'ESTIMATED', false, 0.8, 't', now(), now(), now() + interval '600 s', now()
            FROM generate_series(1, 100000)""")
        db.execute("ANALYZE hazard_events")
    store = PostgresStore(empty_postgres)
    plan = store.explain_nearby(22.5, 88.3, 1400, time.time())
    assert "hazard_events_live_position" in plan and "Seq Scan" not in plan
    times = []
    for i in range(50):
        started = time.perf_counter()
        store.live_events_near(10 + i * 0.4, 72 + i * 0.3, 1400, time.time())
        times.append((time.perf_counter() - started) * 1000)
    print(f"nearby search, 100,000 live events: {np.median(times):.1f} ms median")
    assert np.median(times) < 100
    store.close()


def test_copies_sent_at_the_same_moment_are_stored_once(empty_postgres):
    store, results = PostgresStore(empty_postgres), []
    event = EventIn.model_validate(event2(ttl=600))
    barrier = threading.Barrier(8)

    def save():
        barrier.wait()
        results.append(store.save_event(event, NOW))

    threads = [threading.Thread(target=save) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["created"] + ["duplicate"] * 7
    [stored] = store.recent_events(NOW, 10)
    assert len(stored["history"]) == 1
    store.close()


def test_backend_recovers_when_the_database_comes_back(empty_postgres, clock):
    with TestClient(create_app(Settings({"NODE-01": KEY}, ADMIN, empty_postgres), clock)) as client:
        assert send(client, event2()).status_code == 201
        with psycopg.connect(empty_postgres, autocommit=True) as db:
            db.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                       "WHERE datname = current_database() AND pid <> pg_backend_pid()")
        assert nearby(client)["events"]


def test_unreachable_database_refuses_events_and_logs_no_private_data(clock):
    url = "postgresql://someone:" + "very-secret-word@127.0.0.1:9/none"
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter([]))
    logging.getLogger().addHandler(handler)
    try:
        with TestClient(create_app(Settings({"NODE-01": KEY}, ADMIN, url), clock)) as client:
            assert client.get("/api/v1/health/live").status_code == 200
            assert code(send(client, event2())) == (503, "DATABASE_UNAVAILABLE")
            body = {"latitude": 22.576123, "longitude": 88.361234, "accuracy_m": 5}
            answer = client.post("/api/v1/events/nearby", json=body)
            assert code(answer) == (503, "DATABASE_UNAVAILABLE")
    finally:
        logging.getLogger().removeHandler(handler)
    text = stream.getvalue()
    assert "database error" in text
    # The time of a log line can look like a coordinate, for example 08:35:22.576.
    untimed = re.sub(r"T\d\d:\d\d:\d\d\.\d+", "", text)
    for private in ("very-secret-word", "22.576", "88.361"):
        assert private not in untimed


def test_failed_statement_does_not_log_the_position(empty_postgres, clock, caplog):
    with TestClient(create_app(Settings({"NODE-01": KEY}, ADMIN, empty_postgres), clock)) as client:
        with psycopg.connect(empty_postgres, autocommit=True) as db:
            db.execute("ALTER TABLE hazard_events RENAME TO hidden")
        try:
            body = {"latitude": 22.576123, "longitude": 88.361234, "accuracy_m": 5}
            assert client.post("/api/v1/events/nearby", json=body).status_code == 503
        finally:
            with psycopg.connect(empty_postgres, autocommit=True) as db:
                db.execute("ALTER TABLE hidden RENAME TO hazard_events")
    clocks = ("created", "msecs", "relativeCreated", "asctime")  # may look like coordinates
    dumped = json.dumps([{k: str(v) for k, v in vars(r).items() if k not in clocks} for r in caplog.records])
    assert "database error" in dumped and "22.576" not in dumped


def test_sqlite_data_can_be_copied(empty_postgres, tmp_path):
    source = Store(tmp_path / "s.db")
    source.save_event(EventIn.model_validate(event2(ttl=600, evidence={"range_m": 9})), NOW)
    source.save_event(EventIn.model_validate(event2(
        at=5, ttl=600, validation_state="CLEARED")), NOW + 5)
    source.save_event(EventIn.model_validate(event2(
        event_id=str(uuid.uuid4()), latitude=None, longitude=None,
        location_quality="UNKNOWN", ttl=600)), NOW + 6)
    source.add_node_key("BIKE", "f" * 64, NOW)
    expected = source.recent_events(NOW + 6, 10)
    source.close()
    assert db_tools.copy_from_sqlite(tmp_path / "s.db", empty_postgres) == 2
    assert db_tools.copy_from_sqlite(tmp_path / "s.db", empty_postgres) == 0  # nothing twice
    target = PostgresStore(empty_postgres)
    assert target.recent_events(NOW + 6, 10) == expected
    assert target.node_for_key("f" * 64) == "BIKE"
    target.close()


def test_clock_type_helper_is_exact():
    """Stored times must compare equal to the ones that were sent."""
    moment = START + timedelta(microseconds=123457)
    assert db_tools.from_epoch(moment.timestamp()) == moment
    assert Clock()() == NOW
