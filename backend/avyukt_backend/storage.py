"""What the API needs from a database, and how one is chosen."""

from typing import Protocol

LIVE_STATES = ("CANDIDATE", "CONFIRMED")
FINAL_STATES = ("CLEARED", "RETRACTED")
RETENTION_S = 7 * 86400
# Afterwards an old event no longer tells which motorcycle was there.
UNLINK_AFTER_S = 86400


class EventConflict(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Storage(Protocol):
    """Times are UTC epoch seconds. Both databases pass the same tests."""

    errors: tuple[type[Exception], ...]  # raised when the database fails

    def close(self) -> None: ...
    def check(self) -> None:
        """Raise one of `errors` if the database cannot be used."""
    def save_event(self, event, now) -> str:
        """Store an event. Returns 'created', 'updated' or 'duplicate'."""
    def close_event(self, event_id, state, now) -> dict | None:
        """Close an event for an operator. None if there is no such event."""
    def event(self, event_id, now) -> dict | None: ...
    def live_events_near(self, latitude, longitude, radius_m, now) -> list[dict]:
        """Every live hazard within the radius, and perhaps some just outside."""
    def recent_events(self, now, limit, active=None) -> list[dict]:
        """Latest first. active: True for live events, False for ended ones, None for all."""
    def save_heartbeat(self, beat, now) -> None: ...
    def nodes(self) -> list[dict]: ...
    def nodes_near(self, latitude, longitude, radius_m, seen_after) -> list[dict]: ...
    def add_node_key(self, node_id, key_hash, now) -> bool:
        """False if the node already has a key."""
    def remove_node_key(self, node_id, now, retract=False) -> tuple[int, int] | None:
        """Revoke a key and, if asked, withdraw the node's live hazards, as one step.
        Returns how many hazards stay live and how many were withdrawn, or None if
        the node has no key."""
    def registered_nodes(self) -> list[str]:
        """Names only."""
    def node_for_key(self, key_hash) -> str | None: ...


def is_postgres(database: str) -> bool:
    return database.startswith(("postgresql://", "postgres://"))


def open_storage(database: str) -> Storage:
    if is_postgres(database):
        from .postgres import PostgresStore  # its packages are optional
        return PostgresStore(database)
    from .store import Store
    return Store(database)
