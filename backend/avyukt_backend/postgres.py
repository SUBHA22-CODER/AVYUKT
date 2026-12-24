"""PostgreSQL/PostGIS storage. The tables are made by the migrations.

Distances use PostGIS geography: metres on the round earth, with a spatial index.
"""

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, Double, ForeignKey, Identity, MetaData, Table, Text,
    bindparam, create_engine, delete, func, insert, select, text, update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.types import UserDefinedType

from .database import engine_url, from_epoch, head_revision
from .schemas import HAZARD_TYPES
from .storage import FINAL_STATES, LIVE_STATES, RETENTION_S, UNLINK_AFTER_S, EventConflict

_MAINTENANCE_LOCK = 4_720_001


class Geography(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **_):
        return "geography(Point, 4326)"


_metadata = MetaData()
_time = DateTime(timezone=True)
events = Table(
    "hazard_events", _metadata,
    Column("event_id", Text, primary_key=True), Column("node_id", Text), Column("camera_id", Text),
    Column("event_type", Text), Column("source_type", Text), Column("severity", Text),
    Column("state", Text), Column("position", Geography), Column("location_quality", Text),
    Column("location_accuracy_m", Double), Column("road_direction_deg", Double),
    Column("affects_all_directions", Boolean), Column("confidence", Double),
    Column("visibility_class", Text), Column("object_label", Text),
    Column("lane_occupied", Boolean), Column("health_state", Text),
    Column("detector_version", Text), Column("evidence", JSONB), Column("simulated", Boolean),
    Column("first_observed_at", _time), Column("observed_at", _time),
    Column("expires_at", _time), Column("received_at", _time),
)
history = Table(
    "event_history", _metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("event_id", Text, ForeignKey("hazard_events.event_id", ondelete="CASCADE")),
    Column("state", Text), Column("source", Text), Column("at", _time),
)
nodes = Table(
    "nodes", _metadata,
    Column("node_id", Text, primary_key=True), Column("fixed_position", Geography),
    Column("last_seen", _time), Column("heartbeat", JSONB),
)
node_keys = Table(
    "node_keys", _metadata,
    Column("node_id", Text, primary_key=True), Column("key_hash", Text),
    Column("created_at", _time),
)

_TIMES = ("first_observed_at", "observed_at", "expires_at", "received_at")
_COLUMNS = [c for c in events.c if c.name != "position"] + [
    func.ST_Y(text("position::geometry")).label("latitude"),
    func.ST_X(text("position::geometry")).label("longitude"),
]
# Written out, not sent as parameters, so that the planner can use the partial index.
_LIVE_HAZARD = text(
    f"state IN {LIVE_STATES} AND event_type IN {tuple(t.value for t in HAZARD_TYPES)}")


def _point(latitude, longitude):
    if latitude is None:
        return None
    return func.ST_SetSRID(func.ST_MakePoint(
        bindparam(None, longitude, Double), bindparam(None, latitude, Double)), 4326,
    ).cast(Geography)


def _within(column, latitude, longitude, radius_m):
    return func.ST_DWithin(column, _point(latitude, longitude), radius_m)


def _event(row) -> dict:
    return dict(row) | {name: row[name].timestamp() for name in _TIMES}


class PostgresStore:
    errors = (SQLAlchemyError,)

    def __init__(self, url):
        # hide_parameters: an error message must never contain a rider's position.
        self._engine = create_engine(
            engine_url(url), hide_parameters=True, pool_pre_ping=True, pool_timeout=5,
            connect_args={"connect_timeout": 3, "options": "-c statement_timeout=5000"})
        self._head = head_revision()

    def close(self):
        self._engine.dispose()

    def check(self):
        with self._engine.connect() as db:
            found = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        if found != self._head:
            raise SQLAlchemyError("the database schema does not match this program")

    @staticmethod
    def _tidy(db, now):
        """Expire, unlink and delete. One request at a time; the others skip it."""
        if not db.execute(select(func.pg_try_advisory_xact_lock(_MAINTENANCE_LOCK))).scalar():
            return
        overdue = (
            update(events)
            .where(events.c.state.in_(LIVE_STATES), events.c.expires_at <= from_epoch(now))
            .values(state="EXPIRED").returning(
                events.c.event_id,
                # A late event had expired before it came.
                func.greatest(events.c.expires_at, events.c.received_at).label("at")).cte())
        db.execute(insert(history).from_select(
            ["event_id", "state", "source", "at"],
            select(overdue.c.event_id, text("'EXPIRED'"), text("'SYSTEM'"), overdue.c.at)))
        db.execute(
            update(events).where(
                events.c.source_type == "mobile_camera", events.c.node_id.is_not(None),
                events.c.received_at < from_epoch(now - UNLINK_AFTER_S))
            .values(node_id=None, camera_id=None))
        db.execute(delete(events).where(events.c.expires_at < from_epoch(now - RETENTION_S)))

    def save_event(self, event, now) -> str:
        values = event.stored() | {
            "state": event.validation_state.value, "received_at": from_epoch(now),
            "observed_at": event.observed_at, "expires_at": event.expires_at,
        }
        for name in ("schema_version", "validation_state", "created_at"):
            del values[name]
        latitude, longitude = values.pop("latitude"), values.pop("longitude")
        values["position"] = _point(latitude, longitude)
        event_id = values["event_id"]
        with self._engine.begin() as db:
            self._tidy(db, now)
            created = db.execute(
                pg_insert(events).values(**values, first_observed_at=values["observed_at"])
                .on_conflict_do_nothing().returning(events.c.event_id)).scalar()
            if created:
                outcome, before = "created", None
            else:
                old = db.execute(select(
                    events.c.node_id, events.c.event_type, events.c.observed_at, events.c.state,
                ).where(events.c.event_id == event_id).with_for_update()).one()
                if (old.node_id, old.event_type) != (values["node_id"], values["event_type"]):
                    raise EventConflict("EVENT_ID_IN_USE", "event_id belongs to another event")
                if values["observed_at"] <= old.observed_at:
                    return "duplicate"
                if old.state in FINAL_STATES:
                    raise EventConflict("EVENT_CLOSED", "the event was already closed")
                db.execute(update(events).where(events.c.event_id == event_id).values(**values))
                outcome, before = "updated", old.state
            if before != values["state"]:
                db.execute(insert(history).values(
                    event_id=event_id, state=values["state"], source="NODE", at=from_epoch(now)))
        return outcome

    def close_event(self, event_id, state, now):
        with self._engine.begin() as db:
            self._tidy(db, now)
            old = db.execute(select(events.c.state).where(
                events.c.event_id == event_id).with_for_update()).scalar()
            if old is None:
                return None
            if old in FINAL_STATES:
                raise EventConflict("EVENT_CLOSED", "the event was already closed")
            db.execute(update(events).where(events.c.event_id == event_id).values(state=state))
            db.execute(insert(history).values(
                event_id=event_id, state=state, source="OPERATOR", at=from_epoch(now)))
        return self.event(event_id, now)

    def _with_history(self, db, query):
        found = [_event(row) for row in db.execute(query).mappings()]
        steps = {e["event_id"]: [] for e in found}
        for row in db.execute(
                select(history.c.event_id, history.c.state, history.c.source, history.c.at)
                .where(history.c.event_id.in_(steps)).order_by(history.c.id)):
            steps[row.event_id].append(
                {"state": row.state, "source": row.source, "at": row.at.timestamp()})
        return [e | {"history": steps[e["event_id"]]} for e in found]

    def event(self, event_id, now):
        with self._engine.begin() as db:
            self._tidy(db, now)
            found = self._with_history(
                db, select(*_COLUMNS).where(events.c.event_id == event_id))
        return found[0] if found else None

    def recent_events(self, now, limit, active=None) -> list[dict]:
        query = select(*_COLUMNS).order_by(events.c.received_at.desc()).limit(limit)
        if active is not None:
            live = events.c.state.in_(LIVE_STATES)
            query = query.where(live if active else ~live)
        with self._engine.begin() as db:
            self._tidy(db, now)
            return self._with_history(db, query)

    @staticmethod
    def _nearby(latitude, longitude, radius_m, now):
        return select(*_COLUMNS).where(
            _LIVE_HAZARD, events.c.expires_at > from_epoch(now),
            _within(events.c.position, latitude, longitude, radius_m))

    def live_events_near(self, latitude, longitude, radius_m, now) -> list[dict]:
        with self._engine.connect() as db:
            return [_event(row) for row in db.execute(
                self._nearby(latitude, longitude, radius_m, now)).mappings()]

    def explain_nearby(self, latitude, longitude, radius_m, now) -> str:
        """The database's plan for the search, for the test of the index."""
        query = self._nearby(latitude, longitude, radius_m, now)
        with self._engine.connect() as db:
            compiled = query.compile(db)
            rows = db.exec_driver_sql("EXPLAIN " + str(compiled), compiled.params)
            return "\n".join(row[0] for row in rows)

    def save_heartbeat(self, beat, now) -> None:
        values = {
            "fixed_position": _point(beat.latitude, beat.longitude),
            "last_seen": from_epoch(now), "heartbeat": beat.model_dump(mode="json"),
        }
        with self._engine.begin() as db:
            db.execute(pg_insert(nodes).values(node_id=beat.node_id, **values)
                       .on_conflict_do_update(index_elements=["node_id"], set_=values))

    def nodes(self) -> list[dict]:
        with self._engine.connect() as db:
            rows = db.execute(select(nodes.c.heartbeat, nodes.c.last_seen)
                              .order_by(nodes.c.node_id)).all()
        return [row.heartbeat | {"last_seen": row.last_seen.timestamp()} for row in rows]

    def nodes_near(self, latitude, longitude, radius_m, seen_after) -> list[dict]:
        with self._engine.connect() as db:
            return list(db.execute(select(nodes.c.heartbeat).where(
                nodes.c.last_seen >= from_epoch(seen_after),
                _within(nodes.c.fixed_position, latitude, longitude, radius_m))).scalars())

    def add_node_key(self, node_id, key_hash, now) -> bool:
        with self._engine.begin() as db:
            return db.execute(
                pg_insert(node_keys)
                .values(node_id=node_id, key_hash=key_hash, created_at=from_epoch(now))
                .on_conflict_do_nothing().returning(node_keys.c.node_id)).scalar() is not None

    def remove_node_key(self, node_id, now, retract=False) -> tuple[int, int] | None:
        with self._engine.begin() as db:
            if not db.execute(
                    delete(node_keys).where(node_keys.c.node_id == node_id)).rowcount:
                return None
            live = db.execute(select(events.c.event_id).where(
                _LIVE_HAZARD, events.c.node_id == node_id,
                events.c.expires_at > from_epoch(now)).with_for_update()).scalars().all()
            if not retract:
                return len(live), 0
            if live:
                db.execute(update(events).where(events.c.event_id.in_(live))
                           .values(state="RETRACTED"))
                db.execute(insert(history), [
                    {"event_id": event_id, "state": "RETRACTED", "source": "OPERATOR",
                     "at": from_epoch(now)} for event_id in live])
            return 0, len(live)

    def registered_nodes(self) -> list[str]:
        with self._engine.connect() as db:
            return list(db.execute(select(node_keys.c.node_id)).scalars())

    def node_for_key(self, key_hash) -> str | None:
        with self._engine.connect() as db:
            return db.execute(select(node_keys.c.node_id).where(
                node_keys.c.key_hash == key_hash)).scalar()
