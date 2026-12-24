"""Turns detector output into time-limited events."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def severity(state, visibility_class=None, lane_occupied=None) -> str:
    """How serious a hazard is. Confidence, how sure we are, is separate."""
    if state == "CANDIDATE":
        return "LOW"
    if visibility_class == "SEVERE" or (visibility_class is None and lane_occupied):
        return "HIGH"
    return "MEDIUM"


def event_payload(node, event_type, state, confidence, observed_at, expires_at,
                  detector_version, event_id=None, **details) -> dict:
    """One event in format 2.0. details replaces any of the defaults below."""
    everyone = event_type == "visibility_degradation"
    return {
        "schema_version": "2.0",
        "event_id": event_id or str(uuid.uuid4()),
        "node_id": node["node_id"],
        "camera_id": node.get("camera_id"),
        "event_type": event_type,
        "severity": severity(
            state, details.get("visibility_class"), details.get("lane_occupied")),
        "source_type": "roadside_camera",
        "latitude": node.get("latitude"),
        "longitude": node.get("longitude"),
        "location_quality": "NODE_POSITION",
        "simulated": node.get("simulated", False),
        "road_direction_deg": None if everyone else node.get("road_direction_deg"),
        "affects_all_directions": everyone,
        "confidence": confidence,
        "validation_state": state,
        "detector_version": detector_version,
        "observed_at": _iso(observed_at),
        "created_at": _iso(observed_at),
        "expires_at": _iso(expires_at),
        "visibility_class": None,
        "object_label": None,
        "lane_occupied": None,
    } | details


@dataclass
class _Entry:
    event_id: str
    signature: tuple
    sent_at: datetime
    expires_at: datetime
    payload: dict


class EventLedger:
    """Publishes each hazard when it appears, changes, needs renewal or clears.

    Events expire on their own, so a node that dies or loses its camera cannot
    leave a hazard active. Nothing is renewed unless it is observed again.
    """

    def __init__(self, node, publish, ttl_s: float = 60.0, renew_s: float = 15.0):
        if not 0 < renew_s < ttl_s:
            raise ValueError("renew_s must be positive and shorter than ttl_s")
        # node_id, latitude, longitude, road_direction_deg; optional camera_id, simulated
        self._node = node
        self._publish = publish
        self._ttl = timedelta(seconds=ttl_s)
        self._renew = timedelta(seconds=renew_s)
        self._entries: dict[str, _Entry] = {}

    def observe(self, key, event_type, state, confidence, now, detector_version, **details):
        entry = self._entries.get(key)
        if entry and now >= entry.expires_at:
            entry = None  # the old event is over; this is a new one
        signature = (state, details.get("visibility_class"))
        if entry and entry.signature == signature and now - entry.sent_at < self._renew:
            return
        payload = event_payload(
            self._node, event_type, state, confidence, now, now + self._ttl,
            detector_version, entry.event_id if entry else None, **details)
        self._entries[key] = _Entry(
            payload["event_id"], signature, now, now + self._ttl, payload
        )
        self._publish(payload)

    def clear(self, key, now) -> None:
        """The hazard was observed to be gone."""
        entry = self._entries.pop(key, None)
        if entry and now < entry.expires_at:
            self._publish(entry.payload | {
                "validation_state": "CLEARED",
                "observed_at": _iso(now), "created_at": _iso(now),
                "expires_at": _iso(now + self._ttl),
            })

    def is_live(self, key, now) -> bool:
        entry = self._entries.get(key)
        return entry is not None and now < entry.expires_at

    def prune(self, now) -> None:
        self._entries = {k: e for k, e in self._entries.items() if now < e.expires_at}
