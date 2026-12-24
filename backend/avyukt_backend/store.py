"""SQLite storage. Times are UTC epoch seconds.

Position search is a bounding box on indexed columns. That suits one computer;
postgres.py is for larger networks.
"""

import json
import math
import sqlite3
import threading

from .schemas import severity_of_old_event
from .storage import FINAL_STATES, RETENTION_S, UNLINK_AFTER_S, EventConflict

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
CREATE INDEX IF NOT EXISTS events_expires ON events (expires_at);
CREATE INDEX IF NOT EXISTS events_received ON events (received_at);
CREATE INDEX IF NOT EXISTS events_linked ON events (received_at)
    WHERE source_type = 'mobile_camera' AND node_id <> '';
CREATE TABLE IF NOT EXISTS event_state_history (
    event_id TEXT NOT NULL REFERENCES events ON DELETE CASCADE,
    state TEXT NOT NULL, at REAL NOT NULL, source TEXT NOT NULL DEFAULT 'NODE'
);
CREATE INDEX IF NOT EXISTS history_event ON event_state_history (event_id);
CREATE TABLE IF NOT EXISTS node_keys (
    node_id TEXT PRIMARY KEY, key_hash TEXT NOT NULL UNIQUE, created_at REAL NOT NULL
);
"""
_LIVE = "('CANDIDATE', 'CONFIRMED')"
_HAZARDS = "('visibility_degradation', 'stationary_obstruction')"


def _box(latitude, longitude, radius_m):
    dlat = math.degrees(radius_m / 6_371_000)
    dlon = dlat / max(0.01, math.cos(math.radians(latitude)))
    # Longitude wrap-around at the antimeridian is not handled.
    return latitude - dlat, latitude + dlat, longitude - dlon, longitude + dlon


def _columns(db, table):
    return [row["name"] for row in db.execute(f"PRAGMA table_info({table})")]


def _upgrade(db):
    """Bring a file written by an earlier version up to date."""
    _upgrade_to_format_2(db)
    history = _columns(db, "event_state_history")
    if history and "source" not in history:
        with db:
            db.execute("ALTER TABLE event_state_history "
                       "ADD COLUMN source TEXT NOT NULL DEFAULT 'NODE'")


def _upgrade_to_format_2(db):
    columns = _columns(db, "events")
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
    event["node_id"] = event["node_id"] or None  # empty once the link is removed
    for name in ("affects_all_directions", "lane_occupied", "simulated"):
        if event[name] is not None:
            event[name] = bool(event[name])
    return event


class Store:
    errors = (sqlite3.Error,)

    def __init__(self, path, retention_s: float = RETENTION_S):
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
        """Expire, unlink and delete. Call within a transaction."""
        self._db.execute(
            "INSERT INTO event_state_history SELECT event_id, 'EXPIRED', "
            "MAX(expires_at, received_at), 'SYSTEM' "  # a late event expired before it came
            f"FROM events WHERE state IN {_LIVE} AND expires_at <= ?", (now,))
        self._db.execute(
            f"UPDATE events SET state = 'EXPIRED' WHERE state IN {_LIVE} AND expires_at <= ?",
            (now,))
        self._db.execute(
            "UPDATE events SET node_id = '', camera_id = NULL "
            "WHERE source_type = 'mobile_camera' AND node_id <> '' AND received_at < ?",
            (now - UNLINK_AFTER_S,))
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
                self._add_history(event_id, values["state"], now, "NODE")
            return outcome

    def _add_history(self, event_id, state, now, source):
        self._db.execute(
            "INSERT INTO event_state_history VALUES (?, ?, ?, ?)", (event_id, state, now, source))

    def close_event(self, event_id, state, now) -> dict | None:
        with self._lock, self._db:
            self._expire(now)
            old = self._db.execute(
                "SELECT state FROM events WHERE event_id = ?", (event_id,)).fetchone()
            if old is None:
                return None
            if old["state"] in FINAL_STATES:
                raise EventConflict("EVENT_CLOSED", "the event was already closed")
            self._db.execute("UPDATE events SET state = ? WHERE event_id = ?", (state, event_id))
            self._add_history(event_id, state, now, "OPERATOR")
        return self.event(event_id, now)

    def event(self, event_id, now) -> dict | None:
        found = self._with_history("WHERE event_id = ?", event_id, now)
        return found[0] if found else None

    def live_events_near(self, latitude, longitude, radius_m, now) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                f"SELECT * FROM events WHERE state IN {_LIVE} AND expires_at > ? "
                f"AND event_type IN {_HAZARDS} "
                "AND latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?",
                (now, *_box(latitude, longitude, radius_m))).fetchall()
        return [_event(row) for row in rows]

    def recent_events(self, now, limit, active=None) -> list[dict]:
        which = {None: "", True: f"WHERE state IN {_LIVE}", False: f"WHERE state NOT IN {_LIVE}"}
        return self._with_history(
            f"{which[active]} ORDER BY received_at DESC LIMIT ?", limit, now)

    def _with_history(self, condition, value, now):
        with self._lock, self._db:
            self._expire(now)
            events = [_event(row) for row in self._db.execute(
                f"SELECT * FROM events {condition}", (value,))]
            for event in events:
                event["history"] = [dict(row) for row in self._db.execute(
                    "SELECT state, source, at FROM event_state_history WHERE event_id = ? "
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

    def add_node_key(self, node_id, key_hash, now) -> bool:
        with self._lock, self._db:
            return self._db.execute(
                "INSERT OR IGNORE INTO node_keys VALUES (?, ?, ?)",
                (node_id, key_hash, now)).rowcount > 0

    def remove_node_key(self, node_id, now, retract=False) -> tuple[int, int] | None:
        with self._lock, self._db:
            if not self._db.execute(
                    "DELETE FROM node_keys WHERE node_id = ?", (node_id,)).rowcount:
                return None
            self._expire(now)
            live = [row["event_id"] for row in self._db.execute(
                f"SELECT event_id FROM events WHERE state IN {_LIVE} "
                f"AND event_type IN {_HAZARDS} AND node_id = ?", (node_id,))]
            if not retract:
                return len(live), 0
            for event_id in live:
                self._db.execute(
                    "UPDATE events SET state = 'RETRACTED' WHERE event_id = ?", (event_id,))
                self._add_history(event_id, "RETRACTED", now, "OPERATOR")
            return 0, len(live)

    def registered_nodes(self) -> list[str]:
        with self._lock:
            return [row["node_id"] for row in self._db.execute("SELECT node_id FROM node_keys")]

    def node_for_key(self, key_hash) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT node_id FROM node_keys WHERE key_hash = ?", (key_hash,)).fetchone()
        return row and row["node_id"]
