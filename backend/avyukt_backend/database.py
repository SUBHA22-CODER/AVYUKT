"""PostgreSQL maintenance. The address is read from AVYUKT_DATABASE.

    python -m avyukt_backend.database upgrade            # create or update the tables
    python -m avyukt_backend.database current            # show the schema version
    python -m avyukt_backend.database copy-sqlite FILE   # copy an existing SQLite file
"""

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from .storage import is_postgres

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def from_epoch(seconds: float) -> datetime:
    """Rounded to microseconds, so that it equals the time it was made from."""
    return _EPOCH + timedelta(microseconds=round(seconds * 1e6))


def engine_url(url: str) -> str:
    return "postgresql+psycopg://" + url.split("://", 1)[1]


def _config(url=None) -> Config:
    config = Config()
    config.set_main_option("script_location", "avyukt_backend:migrations")
    config.attributes["url"] = url  # not an option, so it is never written to a file
    return config


def head_revision() -> str:
    return ScriptDirectory.from_config(_config()).get_current_head()


def upgrade(url: str) -> None:
    command.upgrade(_config(url), "head")


def downgrade(url: str) -> None:
    """Remove all AVYUKT tables and their data. Used by the tests."""
    command.downgrade(_config(url), "base")


def current(url: str) -> str | None:
    engine = create_engine(engine_url(url))
    try:
        with engine.connect() as db:
            if db.execute(text("SELECT to_regclass('alembic_version')")).scalar() is None:
                return None
            return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()


def copy_from_sqlite(path, url) -> int:
    """Copy events, history, nodes and keys. Returns how many events were new."""
    from sqlalchemy.dialects.postgresql import insert

    from .postgres import _point, events, history, node_keys, nodes
    from .store import Store
    Store(path).close()  # brings an old file up to date
    source = sqlite3.connect(path)
    source.row_factory = sqlite3.Row
    engine = create_engine(engine_url(url), hide_parameters=True)
    copied = 0
    try:
        with engine.begin() as db:
            for row in source.execute("SELECT * FROM events ORDER BY received_at"):
                values = dict(row)
                position = _point(values.pop("latitude"), values.pop("longitude"))
                values |= {
                    "evidence": json.loads(row["evidence"]), "node_id": row["node_id"] or None,
                    "position": position,
                }
                for name in ("affects_all_directions", "lane_occupied", "simulated"):
                    values[name] = None if row[name] is None else bool(row[name])
                for name in ("first_observed_at", "observed_at", "expires_at", "received_at"):
                    values[name] = from_epoch(row[name])
                if not db.execute(insert(events).values(**values).on_conflict_do_nothing()
                                  .returning(events.c.event_id)).scalar():
                    continue
                copied += 1
                for step in source.execute(
                        "SELECT * FROM event_state_history WHERE event_id = ? ORDER BY rowid",
                        (row["event_id"],)):
                    db.execute(insert(history).values(
                        event_id=step["event_id"], state=step["state"], source=step["source"],
                        at=from_epoch(step["at"])))
            for row in source.execute("SELECT * FROM nodes"):
                db.execute(insert(nodes).values(
                    node_id=row["node_id"], heartbeat=json.loads(row["heartbeat"]),
                    fixed_position=_point(row["latitude"], row["longitude"]),
                    last_seen=from_epoch(row["last_seen"])).on_conflict_do_nothing())
            for row in source.execute("SELECT * FROM node_keys"):
                db.execute(insert(node_keys).values(
                    node_id=row["node_id"], key_hash=row["key_hash"],
                    created_at=from_epoch(row["created_at"])).on_conflict_do_nothing())
    finally:
        source.close()
        engine.dispose()
    return copied


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("upgrade")
    actions.add_parser("current")
    actions.add_parser("copy-sqlite").add_argument("file", type=Path)
    args = parser.parse_args(argv)
    url = os.environ.get("AVYUKT_DATABASE", "")
    if not is_postgres(url):
        parser.error("AVYUKT_DATABASE must be a postgresql:// address")
    if args.action == "upgrade":
        upgrade(url)
        print("schema version:", current(url))
    elif args.action == "current":
        print("schema version:", current(url), "- this program needs:", head_revision())
    else:
        if not args.file.is_file():
            parser.error("the SQLite file does not exist")
        print("events copied:", copy_from_sqlite(args.file, url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
