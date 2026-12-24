"""SQLite storage. Times are UTC epoch seconds.

Position search is a bounding box on indexed columns. That suits a
demonstrator; a large network would need a geospatial database.
"""

import json
import math
import sqlite3
import threading

from .schemas import severity_of_old_event

_NODES = """(
    node_id TEXT PRIMARY KEY, latitude REAL, longitude REAL,
    last_seen REAL NOT NULL, heartbeat TEXT NOT NULL
)"""
_EVENTS = """(
    event_id TEXT PRIMARY KEY, node_id TEXT NOT NULL, camera_id TEXT,
    event_type TEXT NOT NULL, source_type TEXT NOT NULL, severity TEXT NOT NULL,
    state TEXT NOT NULL, latitude REAL, longitude REAL,
    location_quality TEXT NOT NULL, location_accuracy_m REAL,
    road_direction_deg REAL, affects_all_directions INTEGER NOT NULL,
    confidence REAL NOT NULL, visibility_class TEXT, object_label TEXT,
    lane_occupied INTEGER, health_state TEXT, detector_version TEXT NOT NULL,
    evidence TEXT NOT NULL, simulated INTEGER NOT NULL,
    first_observed_at REAL NOT NULL, observed_at REAL NOT NULL,
    expires_at REAL NOT NULL, received_at REAL NOT NULL
)"""
_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS nodes {_NODES};
CREATE TABLE IF NOT EXISTS events {_EVENTS};
CREATE INDEX IF NOT EXISTS events_live ON events (state, latitude);
CREATE TABLE IF NOT EXISTS event_state_history (
    event_id TEXT NOT NULL REFERENCES events ON DELETE CASCADE,
    state TEXT NOT NULL, at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS history_event ON event_state_history (event_id);
"""
_LIVE = "('CANDIDATE', 'CONFIRMED')"
_HAZARDS = "('visibility_degradation', 'stationary_obstruction')"
FINAL_STATES = {"CLEARED", "RETRACTED"}


class EventConflict(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _box(latitude, longitude, radius_m):
    dlat = math.degrees(radius_m / 6_371_000)
    dlon = dlat / max(0.01, math.cos(math.radians(latitude)))
    # Longitude wrap-around at the antimeridian is not handled.
    return latitude - dlat, latitude + dlat, longitude - dlon, longitude + dlon


def _upgrade(db):
    """Rebuild the tables of a file written before event format 2.0."""
    columns = [row["name"] for row in db.execute("PRAGMA table_info(events)")]
    if not columns or "severity" in columns:
        return
    # Must be off while tables are replaced, or the history would be deleted.
    db.execute("PRAGMA foreign_keys = OFF")
    with db:
        db.execute("BEGIN")
        db.execute(f"CREATE TABLE nodes_new {_NODES}")
        db.execute("INSERT INTO nodes_new SELECT * FROM nodes")
        db.execute(f"CREATE TABLE events_new {_EVENTS}")
        for row in db.execute("SELECT * FROM events").fetchall():
            values = dict(row) | {
                "source_type": "roadside_camera", "evidence": "{}", "simulated": False,
                "location_quality": "NODE_POSITION",
                "severity": severity_of_old_event(
                    row["state"], row["visibility_class"], row["lane_occupied"]).value,
            }
            _insert(db, "events_new", values)
        for table in ("nodes", "events"):
            db.execute(f"DROP TABLE {table}")
            db.execute(f"ALTER TABLE {table}_new RENAME TO {table}")


def _insert(db, table, values):
    db.execute(
        f"INSERT INTO {table} ({', '.join(values)}) "
        f"VALUES ({', '.join(':' + name for name in values)})", values)


def _event(row) -> dict:
    """Undo the conversions SQLite needs."""
    event = dict(row)
    event["evidence"] = json.loads(event["evidence"])
    event["simulated"] = bool(event["simulated"])
    return event


class Store:
    def __init__(self, path, retention_s: float = 7 * 86400):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        _upgrade(self._db)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)
        self._lock = threading.Lock()
        self._retention = retention_s

    def close(self):
        with self._lock:
            self._db.close()

    def check(self):
        with self._lock:
            self._db.execute("SELECT 1 FROM events LIMIT 1").fetchone()

    def _expire(self, now):
        """Mark overdue events and drop old ones. Call within a transaction."""
        self._db.execute(
            "INSERT INTO event_state_history SELECT event_id, 'EXPIRED', expires_at "
            f"FROM events WHERE state IN {_LIVE} AND expires_at <= ?", (now,))
        self._db.execute(
            f"UPDATE events SET state = 'EXPIRED' WHERE state IN {_LIVE} AND expires_at <= ?",
            (now,))
        self._db.execute(
            "DELETE FROM events WHERE expires_at < ?", (now - self._retention,))

    def save_event(self, event, now) -> str:
        """Store an event. Returns 'created', 'updated' or 'duplicate'."""
        values = event.stored() | {
            "state": event.validation_state.value,
            "observed_at": event.observed_at.timestamp(),
            "expires_at": event.expires_at.timestamp(), "received_at": now,
        }
        values["evidence"] = json.dumps(values["evidence"])
        for name in ("schema_version", "validation_state", "created_at"):
            del values[name]
        event_id = values["event_id"]
        with self._lock, self._db:
            self._expire(now)
            old = self._db.execute(
                "SELECT * FROM events WHERE event_id = ?", (event_id,)
            ).fetchone()
            if old is None:
                values["first_observed_at"] = values["observed_at"]
                _insert(self._db, "events", values)
                outcome = "created"
            else:
                if (old["node_id"], old["event_type"]) != (
                    values["node_id"], values["event_type"]
                ):
                    raise EventConflict("EVENT_ID_IN_USE", "event_id belongs to another event")
                if values["observed_at"] <= old["observed_at"]:
                    return "duplicate"
                if old["state"] in FINAL_STATES:
                    raise EventConflict("EVENT_CLOSED", "the event was already closed")
                self._db.execute(
                    f"UPDATE events SET {', '.join(f'{n} = :{n}' for n in values)} "
                    "WHERE event_id = :event_id", values)
                outcome = "updated"
            if old is None or old["state"] != values["state"]:
                self._db.execute(
                    "INSERT INTO event_state_history VALUES (?, ?, ?)",
                    (event_id, values["state"], now))
            return outcome

    def live_events_near(self, latitude, longitude, radius_m, now) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                f"SELECT * FROM events WHERE state IN {_LIVE} AND expires_at > ? "
                f"AND event_type IN {_HAZARDS} "
                "AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?",
                (now, *_box(latitude, longitude, radius_m))).fetchall()
        return [_event(row) for row in rows]

    def recent_events(self, now, limit) -> list[dict]:
        with self._lock, self._db:
            self._expire(now)
            events = [_event(row) for row in self._db.execute(
                "SELECT * FROM events ORDER BY received_at DESC LIMIT ?", (limit,))]
            for event in events:
                event["history"] = [dict(row) for row in self._db.execute(
                    "SELECT state, at FROM event_state_history WHERE event_id = ? "
                    "ORDER BY rowid", (event["event_id"],))]
        return events

    def save_heartbeat(self, beat, now) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO nodes VALUES (?, ?, ?, ?, ?)",
                (beat.node_id, beat.latitude, beat.longitude, now,
                 beat.model_dump_json()))

    def nodes(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM nodes ORDER BY node_id").fetchall()
        return [json.loads(row["heartbeat"]) | {"last_seen": row["last_seen"]} for row in rows]

    def nodes_near(self, latitude, longitude, radius_m, seen_after) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT heartbeat FROM nodes WHERE last_seen >= ? "
                "AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?",
                (seen_after, *_box(latitude, longitude, radius_m))).fetchall()
        return [json.loads(row["heartbeat"]) for row in rows]
