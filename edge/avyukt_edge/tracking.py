"""Follows objects between frames of a moving camera.

Boxes grow and slide quickly as the bike approaches, so each track predicts
where its box will be next. Weak detections may continue a track but never start
one. That second pass is the main idea of ByteTrack; this is not a copy of it.
"""

import itertools
from collections import Counter, deque
from dataclasses import dataclass, field

import numpy as np

from .obstruction import iou


def _state(box):
    """Centre and log size, in which steady growth is a straight line."""
    x1, y1, x2, y2 = box
    return np.array([(x1 + x2) / 2, (y1 + y2) / 2,
                     np.log(max(x2 - x1, 1.0)), np.log(max(y2 - y1, 1.0))])


@dataclass
class Track:
    id: int
    box: tuple  # as detected, not smoothed
    score: float
    first_seen: float
    last_seen: float
    labels: Counter = field(default_factory=Counter)
    seen_as: str = ""  # in the latest picture; label is what it was called most often
    hits: int = 1
    history: deque = field(default_factory=lambda: deque(maxlen=60))  # (time, box, score)
    rate: np.ndarray = field(default_factory=lambda: np.zeros(4))

    @property
    def label(self) -> str:
        return self.labels.most_common(1)[0][0]

    def predict(self, now):
        x, y, w, h = _state(self.box) + self.rate * (now - self.last_seen)
        w, h = np.exp(min(w, 9)) / 2, np.exp(min(h, 9)) / 2
        return x - w, y - h, x + w, y + h


START_SCORE = 0.35


class Tracker:
    def __init__(self, min_iou=0.2, start_score=START_SCORE, keep_score=0.1,
                 lost_after_s=1.2, second_pass=True):
        self._min_iou, self._start, self._keep = min_iou, start_score, keep_score
        self._lost_after, self._second_pass = lost_after_s, second_pass
        self._ids = itertools.count(1)
        self.tracks: list[Track] = []

    def reset(self):
        self.tracks = []

    def update(self, detections, now) -> list[Track]:
        self.tracks = [t for t in self.tracks if now - t.last_seen <= self._lost_after]
        strong = [d for d in detections if d.score >= self._start]
        weak = [d for d in detections if self._keep <= d.score < self._start]
        waiting, new = self._match(self.tracks, strong, now)
        if self._second_pass:
            self._match(waiting, weak, now)
        for detection in new:
            track = Track(next(self._ids), detection.box, detection.score, now, now)
            track.labels[detection.label] = 1
            track.seen_as = detection.label
            track.history.append((now, detection.box, detection.score))
            self.tracks.append(track)
        return self.tracks

    def _match(self, tracks, detections, now):
        """Best overlap first. Returns what was left over on both sides."""
        # The prediction helps when frames are far apart, but it also carries the
        # noise forward. So a track may match where it was or where it should be.
        boxes = [(t.box, t.predict(now)) for t in tracks]
        pairs = sorted(((max(iou(b, d.box) for b in pair), i, j) for i, pair in enumerate(boxes)
                        for j, d in enumerate(detections)), reverse=True)
        used_t, used_d = set(), set()
        for overlap, i, j in pairs:
            if overlap < self._min_iou:
                break
            if i in used_t or j in used_d:
                continue
            used_t.add(i)
            used_d.add(j)
            self._extend(tracks[i], detections[j], now)
        return ([t for i, t in enumerate(tracks) if i not in used_t],
                [d for j, d in enumerate(detections) if j not in used_d])

    @staticmethod
    def _extend(track, detection, now):
        elapsed = max(now - track.last_seen, 1e-3)
        rate = (_state(detection.box) - _state(track.box)) / elapsed
        track.rate = rate if track.hits == 1 else 0.5 * track.rate + 0.5 * rate
        track.box, track.score, track.last_seen = detection.box, detection.score, now
        track.labels[detection.label] += 1
        track.seen_as = detection.label
        track.hits += 1
        track.history.append((now, detection.box, detection.score))
