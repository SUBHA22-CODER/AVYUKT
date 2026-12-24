"""Pipeline for a camera on a moving motorcycle.

The bike passes a hazard once, so an event is sent once and lives long enough to
warn those behind. Riding past never clears it. docs/VISION_EVALUATION.md says
what has been measured, and on what kind of input.
"""

import math
import time
from collections import Counter, deque
from dataclasses import dataclass
from datetime import timedelta

import numpy as np

from .camera import CameraState
from .detection import VEHICLES
from .events import event_payload
from .haze import HazeAnalyser
from .location import Odometer, distance_between, position_ahead
from .motion import CameraGeometry, Judge, Motion, ShakeEstimator, Sighting
from .tracking import START_SCORE, Tracker
from .visibility import VisibilityClass

_POOR = (VisibilityClass.REDUCED, VisibilityClass.SEVERE)


@dataclass(frozen=True)
class MobileConfig:
    obstruction_ttl_s: float = 600.0
    visibility_ttl_s: float = 300.0
    # Agreeing decisions needed in a row, so one lucky fit is not enough.
    confirmations: int = 2
    # Below this the backend never warns riders, so the event stays a candidate.
    min_confidence: float = 0.4
    visibility_confirm_s: float = 5.0
    # While fog lasts, report it again after this distance.
    visibility_repeat_m: float = 500.0
    queue_size: int = 3
    # A second sighting this close to a reported one is taken to be the same object.
    same_place_m: float = 20.0
    same_place_s: float = 120.0
    # Allowance for the unmeasured delay between the phone and this program.
    camera_delay_s: float = 0.5
    # In a curve, straight ahead is not where the bike goes: a parked car outside the
    # curve seems to be in the way. Sideways acceleration in g, about 8 degrees of lean.
    max_sideways_g: float = 0.14
    max_lean_deg: float = 8.0
    turn_window_s: float = 2.5


class MobilePipeline:
    def __init__(self, config, publish, detector=None, location=None, settings=None):
        self._cfg = settings or MobileConfig()
        self._node = {"node_id": config.node_id, "camera_id": config.camera_id,
                      "simulated": config.simulated}
        self._publish, self._detector, self._location = publish, detector, location
        geometry = CameraGeometry(**(config.camera or {}))
        self._tracker, self._judge = Tracker(), Judge(geometry)
        self._shake, self._haze = ShakeEstimator(geometry), HazeAnalyser(geometry, config.haze)
        self._odometer, self._travelled = Odometer(), 0.0
        self._headings = deque()  # (time, heading), one for each change
        self._unmeasured = config.camera_measured is False
        # For the heartbeat. It says how well the position is known, never where.
        self.location_state = "UNKNOWN" if location else "NOT_CONFIGURED"
        self._connection = None
        self._agreed: Counter = Counter()
        self._reported: set[int] = set()
        self._places = deque(maxlen=50)  # (time, latitude, longitude, state) of events
        self._poor_since = None
        self._fog_event = None  # (class, time sent, metres since then, had a position)
        self._latencies = deque(maxlen=200)
        self.shake = self._shake  # for reports about the camera's own movement
        self.visibility = self._haze.interrupted("NO_FRAMES")
        self.obstructions = []
        self.sightings = []  # every object in the latest picture and what was made of it

    def latency_ms(self):
        if not self._latencies:
            return None, None
        return tuple(round(float(v), 1) for v in np.percentile(self._latencies, (50, 95)))

    def idle(self, health) -> None:
        if not health.usable:
            self._interrupt(f"CAMERA_{health.state.value}")

    def _interrupt(self, reason):
        self._tracker.reset()
        self._judge.reset()
        self._shake.reset()
        self._agreed.clear()
        self.obstructions = []
        self.sightings = []
        self._poor_since = None
        self.visibility = self._haze.interrupted(reason)
        if self._location:
            self.location_state = "UNKNOWN"

    def _read_location(self, now, clock):
        """(fix, distance travelled); either may be None."""
        if self._location is None:
            return None, None
        fix = self._location.read(now, clock)
        speed = fix.speed_mps if fix else None
        if fix is None:
            self.location_state = getattr(self._location, "problem", None) or "MISSING"
        else:
            self.location_state = "OK" if speed is not None else "NO_SPEED"
        travelled = self._odometer.update(speed, clock)
        if travelled is None or travelled < self._travelled:
            self._judge.forget_distances()
        self._travelled = travelled or 0.0
        return fix, travelled

    def _turning(self, clock, fix) -> bool:
        """From the change of the GPS heading, and the phone's lean if it is known."""
        lean = getattr(self._location, "lean_deg", lambda _: None)(clock)
        if lean is not None and abs(lean) > self._cfg.max_lean_deg:
            return True
        if fix is None or fix.heading_deg is None:
            self._headings.clear()
            return False
        if not self._headings or self._headings[-1][1] != fix.heading_deg:
            self._headings.append((clock, fix.heading_deg))
        while len(self._headings) > 2 and clock - self._headings[1][0] > self._cfg.turn_window_s:
            self._headings.popleft()
        (then, first), (_, last) = self._headings[0], self._headings[-1]
        # At least a second, or the step of one GPS reading would look like a sharp turn.
        turned = math.radians((last - first + 180) % 360 - 180) / max(clock - then, 1.0)
        return abs(turned) * fix.speed_mps / 9.81 > self._cfg.max_sideways_g

    def decision(self, track, sighting) -> str:
        """The result for one object, in one of four words."""
        if sighting.motion is Motion.MOVING:
            return "MOVING"
        if sighting.motion is Motion.UNKNOWN:
            return "UNCERTAIN"
        if self._agreed[track.id] >= self._cfg.confirmations and not self._unmeasured:
            return "CONFIRMED_OBSTRUCTION" if sighting.in_path else "STATIONARY_BESIDE_PATH"
        return "STATIONARY_CANDIDATE"

    def process(self, frame, health) -> None:
        started = time.perf_counter()
        if frame.connection_id != self._connection:
            if self._connection is not None:
                self._interrupt("RECONNECTED")
            self._connection = frame.connection_id
            if self._location:
                self._location.restart()
        # Dense fog alone can cause LOW_DETAIL, so it is still examined.
        low_detail = (
            health.state is CameraState.DEGRADED and health.reasons == ("LOW_DETAIL",))
        if not (health.usable or low_detail):
            self._interrupt(f"CAMERA_{health.state.value}")
            return
        now, clock = frame.received_at, frame.timestamp
        fix, travelled = self._read_location(now, clock)
        speed = fix.speed_mps if fix else None
        self._shake.update(frame.image, clock)
        self.visibility = self._haze.update(frame.image, clock, self._shake.offset_px)
        self._report_visibility(now, clock, fix, speed)
        if self._detector is not None and not low_detail:
            self._find_obstructions(frame.image, now, clock, fix, travelled)
        self._latencies.append((time.perf_counter() - started) * 1000)

    def _send(self, event_type, state, confidence, now, ttl_s, version, **details):
        if self._unmeasured:
            state = "CANDIDATE"
            details["evidence"] = details["evidence"] | {"camera_measured": False}
        self._publish(event_payload(
            self._node, event_type, state, confidence, now, now + timedelta(seconds=ttl_s),
            version, source_type="mobile_camera", **details))

    def _report_visibility(self, now, clock, fix, speed):
        result = self.visibility
        if result.visibility not in _POOR:
            self._poor_since = None
            if result.visibility is VisibilityClass.CLEAR:
                self._fog_event = None
            return
        if self._poor_since is None:
            self._poor_since = clock
        if clock - self._poor_since < self._cfg.visibility_confirm_s:
            return
        if self._fog_event:
            label, last, metres, placed = self._fog_event
            metres += (speed or 0.0) * (clock - last)
            self._fog_event = (label, clock, metres, placed)
            sent_recently = metres < self._cfg.visibility_repeat_m
            # Without a position it warned nobody, so report it again once there is one.
            if sent_recently and label is result.visibility and (placed or fix is None):
                return
        self._fog_event = (result.visibility, clock, 0.0, fix is not None)
        place = {"location_quality": "UNKNOWN"}
        if fix:
            place = {"latitude": fix.latitude, "longitude": fix.longitude,
                     "location_quality": "NODE_POSITION", "location_accuracy_m": fix.accuracy_m}
        self._send("visibility_degradation", "CONFIRMED", result.confidence, now,
                   self._cfg.visibility_ttl_s, HazeAnalyser.VERSION,
                   visibility_class=result.visibility.value,
                   evidence={"score": round(result.score, 3)}, **place)

    def _find_obstructions(self, image, now, clock, fix, travelled):
        size = (image.shape[1], image.shape[0])
        tracks = self._tracker.update(self._detector.detect(image), clock)
        self._judge.forget_all_but({t.id for t in tracks})
        seen = [(t, self._judge.update(t, travelled, size, self._shake.offset_px))
                for t in tracks if t.last_seen == clock]
        if self._turning(clock, fix):
            seen = [(t, Sighting(Motion.UNKNOWN, "TURNING", s.samples)) for t, s in seen]
        self.sightings = seen
        self.obstructions = [(t, s) for t, s in seen if s.motion is Motion.STATIONARY]
        for track, sighting in seen:
            if sighting.motion is Motion.STATIONARY:
                self._agreed[track.id] += 1
            else:
                self._agreed[track.id] = 0
        queue = sum(t.label in VEHICLES for t, _ in self.obstructions) >= self._cfg.queue_size
        for track, sighting in self.obstructions:
            if (track.id not in self._reported and sighting.in_path
                    and self._agreed[track.id] >= self._cfg.confirmations):
                self._reported.add(track.id)
                self._report_obstruction(track, sighting, now, fix, queue)

    def _report_obstruction(self, track, sighting, now, fix, queue):
        distance = sighting.range_m
        place = {"latitude": fix.latitude, "longitude": fix.longitude,
                 "location_quality": "NODE_POSITION", "location_accuracy_m": fix.accuracy_m}
        if fix.heading_deg is not None:
            latitude, longitude = position_ahead(
                fix.latitude, fix.longitude, fix.heading_deg, distance)
            # GPS error, distance error and the phone's delay are independent.
            accuracy = math.hypot(
                fix.accuracy_m, 0.25 * distance, self._cfg.camera_delay_s * fix.speed_mps)
            place = {"latitude": latitude, "longitude": longitude,
                     "location_quality": "ESTIMATED",
                     "location_accuracy_m": round(accuracy, 1)}
        # Weaker detections only helped to follow the object, so they do not count.
        confidence = float(np.mean([s for _, _, s in track.history if s >= START_SCORE]))
        unsure = queue or confidence < self._cfg.min_confidence or self._unmeasured
        state = "CANDIDATE" if unsure else "CONFIRMED"
        here = (place["latitude"], place["longitude"])
        for then, latitude, longitude, before in self._places:
            if (now - then <= timedelta(seconds=self._cfg.same_place_s)
                    and distance_between(*here, latitude, longitude) <= self._cfg.same_place_m
                    and (before == "CONFIRMED" or state == "CANDIDATE")):
                return
        self._places.append((now, *here, state))
        self._send("stationary_obstruction", state,
                   round(confidence, 3), now, self._cfg.obstruction_ttl_s,
                   self._detector.version, object_label=track.label, lane_occupied=True,
                   road_direction_deg=fix.heading_deg,
                   evidence={"closing": round(sighting.closing, 2),
                             "error": round(sighting.error, 3),
                             "range_m": round(distance, 1), "samples": sighting.samples},
                   **place)
