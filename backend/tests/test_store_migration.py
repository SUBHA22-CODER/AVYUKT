"""A database written before event format 2.0 must open and keep its data."""

import sqlite3

from avyukt_backend.store import Store

# Copied from the store as released in commit e31c2fe.
OLD = """
CREATE TABLE nodes (
    node_id TEXT PRIMARY KEY, latitude REAL NOT NULL, longitude REAL NOT NULL,
    last_seen REAL NOT NULL, heartbeat TEXT NOT NULL
);
CREATE TABLE events (
    event_id TEXT PRIMARY KEY, node_id TEXT NOT NULL, event_type TEXT NOT NULL,
    state TEXT NOT NULL, latitude REAL NOT NULL, longitude REAL NOT NULL,
    road_direction_deg REAL, affects_all_directions INTEGER NOT NULL,
    confidence REAL NOT NULL, visibility_class TEXT, object_label TEXT,
    lane_occupied INTEGER, detector_version TEXT NOT NULL,
    first_observed_at REAL NOT NULL, observed_at REAL NOT NULL,
    expires_at REAL NOT NULL, received_at REAL NOT NULL
);
CREATE INDEX events_live ON events (state, latitude);
CREATE TABLE event_state_history (
    event_id TEXT NOT NULL REFERENCES events ON DELETE CASCADE,
    state TEXT NOT NULL, at REAL NOT NULL
);
CREATE INDEX history_event ON event_state_history (event_id);
INSERT INTO nodes VALUES ('N', 22.5, 88.3, 100, '{"node_id": "N", "camera_state": "ONLINE"}');
INSERT INTO events VALUES ('A', 'N', 'stationary_obstruction', 'CONFIRMED', 22.5, 88.3, 180,
    0, 0.8, NULL, 'car', 1, 'v', 90, 100, 1000, 100);
INSERT INTO events VALUES ('B', 'N', 'visibility_degradation', 'CONFIRMED', 22.5, 88.3, NULL,
    1, 0.7, 'REDUCED', NULL, NULL, 'v', 90, 100, 1000, 101);
INSERT INTO event_state_history VALUES ('A', 'CANDIDATE', 90), ('A', 'CONFIRMED', 100);
"""


def old_file(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.executescript(OLD)
    db.close()
    return path


def test_old_database_keeps_events_nodes_and_history(tmp_path):
    path = old_file(tmp_path)
    for _ in range(2):  # opening it a second time must change nothing
        store = Store(path)
        events = {e["event_id"]: e for e in store.recent_events(now=200, limit=10)}
        assert [s["state"] for s in events["A"]["history"]] == ["CANDIDATE", "CONFIRMED"]
        assert (events["A"]["severity"], events["B"]["severity"]) == ("HIGH", "MEDIUM")
        assert events["A"]["location_quality"] == "NODE_POSITION"
        assert len(store.live_events_near(22.5, 88.3, 100, now=200)) == 2
        assert len(store.nodes()) == 1
        store.close()


def test_history_is_still_removed_with_its_event_after_the_upgrade(tmp_path):
    store = Store(old_file(tmp_path), retention_s=10)
    assert store.recent_events(now=2000, limit=10) == []
    assert store._db.execute("SELECT count(*) FROM event_state_history").fetchone()[0] == 0
    store.close()
