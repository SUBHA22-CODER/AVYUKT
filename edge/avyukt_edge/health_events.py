"""Tells operators when the camera, position, network or queue fails and recovers.

Riders never see these events. Heartbeats show the current state; these keep a
record of faults, including those that happened while the node was offline.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from .camera import CameraState
from .events import event_payload

_CAMERA_FAULTS = {
    CameraState.DISCONNECTED, CameraState.FROZEN,
    CameraState.UNDEREXPOSED, CameraState.OVEREXPOSED,
}


def camera_fault(state) -> str | None:
    return f"CAMERA_{state.value}" if state in _CAMERA_FAULTS else None


def location_fault(state) -> str | None:
    """One name for all, so that a wavering fault stays one event. The heartbeat has
    the exact state. A phone reports no speed at standstill, so that is no fault."""
    usable = state in ("OK", "NO_SPEED", "NOT_CONFIGURED")
    return None if usable else "LOCATION_UNAVAILABLE"


@dataclass
class _Component:
    seen: str | None = None  # latest state, which may not have lasted yet
    since: datetime | None = None
    reported: str | None = None
    event_id: str = ""
    failed_at: datetime | None = None
    sent_at: datetime | None = None


class HealthReporter:
    """Reports a change once it has lasted, so that flickering stays quiet."""

    def __init__(self, node, publish, settle_s=5.0, ttl_s=600.0):
        self._node = node
        self._publish = publish
        self._settle, self._ttl = timedelta(seconds=settle_s), timedelta(seconds=ttl_s)
        self._components: dict[str, _Component] = {}

    def update(self, component: str, fault: str | None, now: datetime) -> None:
        """component is "camera", or anything else for the node itself."""
        entry = self._components.setdefault(component, _Component())
        if entry.since is None or fault != entry.seen:
            entry.seen, entry.since = fault, now
        if fault == entry.reported and fault and now - entry.sent_at >= self._ttl / 2:
            self._send(component, entry, "CONFIRMED", now, {})  # or it would expire
        if fault == entry.reported or now - entry.since < self._settle:
            return
        if entry.reported:
            lasted = round((entry.since - entry.failed_at).total_seconds())
            self._send(component, entry, "CLEARED", now, {"lasted_s": lasted})
        entry.reported = fault
        if fault:
            entry.event_id, entry.failed_at = str(uuid.uuid4()), entry.since
            self._send(component, entry, "CONFIRMED", now, {})

    def _send(self, component, entry, state, now, evidence):
        entry.sent_at = now
        fixed = self._node.get("latitude") is not None
        self._publish(event_payload(
            self._node, "camera_health" if component == "camera" else "node_health",
            state, 1.0, now, now + self._ttl, "health-0.1", entry.event_id,
            source_type="roadside_camera" if fixed else "mobile_camera",
            location_quality="NODE_POSITION" if fixed else "UNKNOWN",
            road_direction_deg=None, health_state=entry.reported, evidence=evidence))
