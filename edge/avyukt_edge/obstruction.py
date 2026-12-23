"""Tracks objects and decides which ones are stationary in the travel lane."""

import itertools
from collections import Counter
from dataclasses import dataclass, field, fields
from enum import Enum

import numpy as np

from .detection import VEHICLES, Detection
from .visibility import polygon_mask


@dataclass(frozen=True)
class ObstructionConfig:
    """Uncalibrated starting points. Raise confirm_s where vehicles queue."""

    candidate_s: float = 5.0
    confirm_s: float = 15.0
    # Movement of the ground-contact point, relative to the box diagonal.
    max_shift: float = 0.12
    min_lane_overlap: float = 0.5
    min_hit_ratio: float = 0.6
    min_confidence: float = 0.4
    lost_after_s: float = 5.0
    match_iou: float = 0.3
    # This many stationary vehicles in the lane looks like a queue.
    queue_size: int = 3

    def __post_init__(self):
        if any(getattr(self, f.name) <= 0 for f in fields(self)):
            raise ValueError("obstruction settings must be > 0")
        if self.confirm_s <= self.candidate_s:
            raise ValueError("confirm_s must exceed candidate_s")


class Stage(str, Enum):
    CANDIDATE = "CANDIDATE"
    CONFIRMED = "CONFIRMED"


@dataclass(frozen=True)
class Obstruction:
    key: str
    stage: Stage
    label: str
    confidence: float  # detector score times detection rate; not a probability
    lane_occupied: bool | None
    box: tuple[float, float, float, float]
    stationary_s: float
    reasons: tuple[str, ...] = ()


def iou(a, b) -> float:
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    overlap = width * height
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])  # noqa: E731
    return overlap / (area(a) + area(b) - overlap)


@dataclass
class _Track:
    box: np.ndarray
    score: float
    last_seen: float
    anchor: np.ndarray
    since: float
    labels: Counter = field(default_factory=Counter)
    hits: int = 1
    frames: int = 1
    key: str | None = None  # set once reported

    @property
    def label(self):
        return self.labels.most_common(1)[0][0]

    def contact(self):
        return np.array([(self.box[0] + self.box[2]) / 2, self.box[3]])

    def restart(self, now):
        self.anchor, self.since = self.contact(), now
        self.hits = self.frames = 1


class ObstructionMonitor:
    def __init__(self, config=None, lane_polygon=None):
        self._cfg = config or ObstructionConfig()
        self._lane = lane_polygon
        self._mask = None
        self._tracks: list[_Track] = []
        self._ids = itertools.count(1)
        # Reported hazards whose track was interrupted: key -> last box.
        self._interrupted: dict[str, np.ndarray] = {}

    def interrupt(self) -> None:
        """The camera cannot be used. Nothing can be confirmed or cleared.

        Reported hazards are remembered so the same object, seen again in the
        same place, continues the same event instead of alerting twice.
        """
        for track in self._tracks:
            if track.key:
                self._interrupted[track.key] = track.box
        self._tracks = []

    def forget(self, key: str) -> None:
        """An interrupted hazard's event has expired."""
        self._interrupted.pop(key, None)

    @property
    def interrupted_keys(self) -> tuple[str, ...]:
        return tuple(self._interrupted)

    def update(
        self, detections: list[Detection], size, now: float, absence_reliable=True
    ) -> tuple[list[Obstruction], list[str]]:
        """Return current obstructions and the keys of those now cleared.

        size is (width, height). When absence_reliable is False, for example in
        fog, an object that disappears is not treated as gone.
        """
        cleared = self._match(detections, now)
        kept = []
        for track in self._tracks:
            if now - track.last_seen <= self._cfg.lost_after_s:
                kept.append(track)
            elif track.key and absence_reliable:
                cleared.append(track.key)
            elif track.key:
                self._interrupted[track.key] = track.box
        self._tracks = kept
        return self._report(size, now), cleared

    def _match(self, detections, now):
        cfg, cleared = self._cfg, []
        pairs = sorted(
            ((iou(t.box, d.box), ti, di)
             for ti, t in enumerate(self._tracks) for di, d in enumerate(detections)),
            reverse=True,
        )
        used_tracks, used_detections = set(), set()
        for overlap, ti, di in pairs:
            if overlap < cfg.match_iou:
                break
            if ti in used_tracks or di in used_detections:
                continue
            used_tracks.add(ti)
            used_detections.add(di)
            track, detection = self._tracks[ti], detections[di]
            track.box = 0.5 * track.box + 0.5 * np.array(detection.box)
            track.score = 0.8 * track.score + 0.2 * detection.score
            track.labels[detection.label] += 1
            track.last_seen = now
            track.hits += 1
            track.frames += 1
            diagonal = np.hypot(*(track.box[2:] - track.box[:2]))
            # The anchor stays put, so slow creeping traffic also adds up.
            if np.linalg.norm(track.contact() - track.anchor) > cfg.max_shift * diagonal:
                track.restart(now)
                if track.key:
                    cleared.append(track.key)
                    track.key = None
        for ti, track in enumerate(self._tracks):
            if ti not in used_tracks:
                track.frames += 1
        for di, detection in enumerate(detections):
            if di not in used_detections:
                box = np.array(detection.box)
                track = _Track(box, detection.score, now, np.zeros(2), now)
                track.anchor = track.contact()
                track.labels[detection.label] = 1
                self._tracks.append(track)
        return cleared

    def _lane_occupied(self, box, size) -> bool | None:
        if not self._lane:
            return None
        if self._mask is None or self._mask.shape != (size[1], size[0]):
            self._mask = polygon_mask(self._lane, *size)
        # Only the bottom of the box touches the road; the top may overhang it.
        x1, y1, x2, y2 = box
        strip = self._mask[int(y2 - 0.2 * (y2 - y1)):int(y2) + 1, int(x1):int(x2) + 1]
        return bool(strip.size and strip.mean() >= self._cfg.min_lane_overlap)

    def _report(self, size, now):
        cfg = self._cfg
        waiting = []
        for track in self._tracks:
            occupied = self._lane_occupied(track.box, size)
            if now - track.since >= cfg.candidate_s and occupied is not False:
                waiting.append((track, occupied))
        queue = sum(t.label in VEHICLES for t, _ in waiting) >= cfg.queue_size
        result = []
        for track, occupied in waiting:
            hit_ratio = track.hits / track.frames
            confidence = min(0.99, track.score * hit_ratio)
            if hit_ratio < cfg.min_hit_ratio and not track.key:
                continue
            reasons = []
            if occupied is None:
                reasons.append("LANE_NOT_CONFIGURED")
            if queue:
                reasons.append("POSSIBLE_QUEUE")
            if confidence < cfg.min_confidence:
                reasons.append("LOW_CONFIDENCE")
            confirmed = now - track.since >= cfg.confirm_s and not reasons
            if track.key is None:
                track.key = self._resume(track.box) or f"obstruction-{next(self._ids)}"
            result.append(Obstruction(
                track.key, Stage.CONFIRMED if confirmed else Stage.CANDIDATE,
                track.label, round(confidence, 3), occupied,
                tuple(float(v) for v in track.box), now - track.since, tuple(reasons),
            ))
        return result

    def _resume(self, box):
        for key, old in self._interrupted.items():
            if iou(old, box) >= 0.5:
                del self._interrupted[key]
                return key
        return None
