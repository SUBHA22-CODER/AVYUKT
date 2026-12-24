"""Events waiting to be sent, kept on disk so that they survive a power cut.

Detection matters more than the queue. If the file is damaged or the disk is
full, the queue carries on in memory and says so in `problem`.
Not safe for use by several threads at once; the publisher holds a lock.
"""

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)


class EventQueue:
    def __init__(self, path=None, max_events=1000):
        """Without a path, events are kept in memory only."""
        self._max = max_events
        self.problem = None
        self._db = self._open(Path(path)) if path else self._connect(":memory:")

    def _open(self, path):
        try:
            return self._connect(path)
        except sqlite3.OperationalError as error:  # no folder, no permission, disk full
            return self._memory(error)
        except sqlite3.DatabaseError as error:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
            aside = path.with_name(f"{path.name}.damaged-{stamp}")
            log.error("event queue file is damaged and was set aside",
                      extra={"reason": str(error), "kept_as": aside.name})
            self.problem = "QUEUE_FILE_DAMAGED"
            try:
                path.rename(aside)
                for suffix in ("-wal", "-shm"):  # they belong to the old file
                    leftover = path.with_name(path.name + suffix)
                    if leftover.exists():
                        leftover.rename(aside.with_name(aside.name + suffix))
                return self._connect(path)
            except (OSError, sqlite3.Error) as second:
                return self._memory(second)

    @staticmethod
    def _connect(path):
        db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            # FULL: an event counts as saved only once it is really on the disk.
            for setting in ("journal_mode = WAL", "synchronous = FULL", "secure_delete = ON"):
                db.execute(f"PRAGMA {setting}")
            [[result]] = db.execute("PRAGMA quick_check(1)").fetchall()
            if result != "ok":
                raise sqlite3.DatabaseError(result)
            db.execute(
                "CREATE TABLE IF NOT EXISTS queue (number INTEGER PRIMARY KEY AUTOINCREMENT, "
                "event_id TEXT NOT NULL UNIQUE, expires_at REAL NOT NULL, event TEXT NOT NULL)")
            return db
        except BaseException:
            db.close()
            raise

    def _memory(self, error):
        log.error("event queue file cannot be used; events are kept in memory only",
                  extra={"reason": str(error)})
        self.problem = "QUEUE_FILE_UNUSABLE"
        return self._connect(":memory:")

    def _leave_disk(self, error):
        """Continue in memory with whatever can still be read."""
        old = self._db
        self._db = self._memory(error)
        try:
            rows = old.execute("SELECT * FROM queue ORDER BY number").fetchall()
            self._db.executemany("INSERT INTO queue VALUES (?, ?, ?, ?)", rows)
        except sqlite3.Error as second:
            log.error("waiting events could not be read back", extra={"reason": str(second)})
        old.close()

    def _run(self, action):
        try:
            return action()
        except sqlite3.DatabaseError as error:
            self._leave_disk(error)
            return action()

    def __len__(self):
        return self._run(lambda: self._db.execute("SELECT COUNT(*) FROM queue").fetchone()[0])

    def put(self, event: dict, now: datetime) -> list[tuple[str, str]]:
        """Add an event, replacing an older version. Returns (event_id, reason) of dropped ones."""
        expires = datetime.fromisoformat(event["expires_at"]).timestamp()
        values = (event["event_id"], expires, json.dumps(event))
        self._run(lambda: self._db.execute(
            "INSERT OR REPLACE INTO queue (event_id, expires_at, event) VALUES (?, ?, ?)", values))
        dropped = []
        if len(self) > self._max:
            dropped = self._drop("expires_at <= ?", now.timestamp(), "EXPIRED")
        if (extra := len(self) - self._max) > 0:
            dropped += self._drop(
                "number IN (SELECT number FROM queue ORDER BY number LIMIT ?)", extra, "QUEUE_FULL")
        return dropped

    def _drop(self, condition, value, reason):
        rows = self._run(lambda: self._db.execute(
            f"DELETE FROM queue WHERE {condition} RETURNING event_id", (value,)).fetchall())
        return [(event_id, reason) for [event_id] in rows]

    def next(self) -> tuple[int, dict] | None:
        """(key, event) of the oldest event, which stays until it is removed."""
        while row := self._run(lambda: self._db.execute(
                "SELECT number, event_id, event FROM queue ORDER BY number LIMIT 1").fetchone()):
            number, event_id, text = row
            try:
                event = json.loads(text)
                datetime.fromisoformat(event["expires_at"])
                if event["event_id"] == event_id:
                    return number, event
            except (ValueError, KeyError, TypeError):
                pass
            # Left in place, it would hold up every event behind it for ever.
            log.error("a damaged event was removed from the queue", extra={"event_id": event_id})
            self.problem = "QUEUE_FILE_DAMAGED"
            self.remove(number)
        return None

    def remove(self, key: int) -> None:
        """Does nothing if a newer version has replaced that event meanwhile."""
        self._run(lambda: self._db.execute("DELETE FROM queue WHERE number = ?", (key,)))

    def close(self):
        self._db.close()
