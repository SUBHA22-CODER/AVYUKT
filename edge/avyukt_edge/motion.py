"""Decides whether an object is stationary while the camera itself is moving.

Plot the object's distance against the distance the bike has travelled. A
stationary object gives a slope of -1, one keeping pace gives 0, an oncoming one
gives less than -1. Braking and accelerating need no special treatment.

Distance needs two clues. The object's height in the picture shows how the
distance changes and is steady when the bike pitches, but the real height is not
known. The point where it meets the road gives the scale, but jumps about when the
bike pitches, so it is averaged over the whole track. Either clue alone fails;
docs/VISION_EVALUATION.md has the comparison.
"""

from collections import deque
from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np

# Typical heights in metres. Only a starting point: the road contact corrects them.
HEIGHTS = {
    "car": 1.55, "truck": 3.0, "bus": 3.1, "motorcycle": 1.45, "bicycle": 1.5, "person": 1.65,
}


@dataclass(frozen=True)
class CameraGeometry:
    hfov_deg: float = 65.0
    height_m: float = 1.2
    horizon: float = 0.42  # height of the horizon in the picture, 0 is the top
    yaw_deg: float = 0.0  # camera turned to the right of the bike's direction
    offset_m: float = 0.0  # camera to the right of the bike's centre

    def __post_init__(self):
        if not (20 <= self.hfov_deg <= 140 and 0.3 <= self.height_m <= 3
                and 0.1 <= self.horizon <= 0.9
                and abs(self.yaw_deg) <= 15 and abs(self.offset_m) <= 0.6):
            raise ValueError("camera geometry is out of range")

    def focal_px(self, width) -> float:
        return width / 2 / np.tan(np.radians(self.hfov_deg / 2))

    def ahead_px(self, width) -> float:
        """The column where the road straight ahead of the camera disappears."""
        return width / 2 - self.focal_px(width) * np.tan(np.radians(self.yaw_deg))


class Motion(str, Enum):
    STATIONARY = "STATIONARY"
    MOVING = "MOVING"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Sighting:
    motion: Motion
    reason: str
    samples: int = 0
    closing: float | None = None  # 1 is stationary, 0 keeps pace, 2 is oncoming
    error: float | None = None
    range_m: float | None = None
    across_m: float | None = None  # to the right of straight ahead
    in_path: bool | None = None


@dataclass(frozen=True)
class JudgeConfig:
    """Checked on simulated roads only."""

    window_s: float = 3.0
    min_samples: int = 4
    min_travel_m: float = 8.0
    max_range_m: float = 60.0
    tolerance: float = 0.3  # allowed difference from a slope of -1, error included
    max_error: float = 0.15
    # Half the lane, less the overlap an object needs before it matters.
    path_half_width_m: float = 1.25
    edge_px: float = 3.0
    # A nearing object keeps its shape. One coming out from behind another does not.
    max_shape_change: float = 0.25  # of height divided by width, within the window
    box_error_px: float = 1.5  # expected error of a box height


@dataclass(frozen=True)
class _Sample:
    time: float
    travelled: float
    range_m: float
    across_m: float
    half_width_m: float
    metres_per_pixel: float
    below_horizon_px: float  # where the object meets the road
    expected_below_px: float  # the same, if it had the typical height
    log_shape: float


class Judge:
    def __init__(self, geometry: CameraGeometry, config: JudgeConfig | None = None):
        self._geometry, self._cfg = geometry, config or JudgeConfig()
        self._samples: dict[int, deque] = {}
        self._contacts: dict[int, deque] = {}

    def reset(self):
        self._samples.clear()
        self._contacts.clear()

    def forget_distances(self) -> None:
        """The bike's distance starts again at zero, so older ones cannot be compared."""
        self._samples.clear()

    def forget_all_but(self, track_ids) -> None:
        self._samples = {k: v for k, v in self._samples.items() if k in track_ids}
        self._contacts = {k: v for k, v in self._contacts.items() if k in track_ids}

    def update(self, track, travelled: float | None, size, horizon_offset_px=0.0) -> Sighting:
        """travelled is the bike's distance in metres, or None if speed is unknown."""
        cfg = self._cfg
        if travelled is None:
            self._samples.pop(track.id, None)
            return Sighting(Motion.UNKNOWN, "NO_SPEED")
        samples = self._samples.setdefault(track.id, deque())
        # A vehicle's real size does not change, so contacts outlive the window.
        contacts = self._contacts.setdefault(track.id, deque(maxlen=60))
        sample = self._measure(track, travelled, size, horizon_offset_px)
        if sample:
            samples.append(sample)
            contacts.append((sample.below_horizon_px, sample.expected_below_px))
        while samples and track.last_seen - samples[0].time > cfg.window_s:
            samples.popleft()
        if len(samples) < cfg.min_samples:
            return Sighting(Motion.UNKNOWN, "FEW_SAMPLES", len(samples))
        if samples[-1].travelled - samples[0].travelled < cfg.min_travel_m:
            return Sighting(Motion.UNKNOWN, "BIKE_TOO_SLOW", len(samples))
        times = np.array([a.time for a in samples])
        trend = np.polyfit(times - times[0], [a.log_shape for a in samples], 1)[0]
        if abs(trend) * (times[-1] - times[0]) > cfg.max_shape_change:
            return Sighting(Motion.UNKNOWN, "SHAPE_CHANGES", len(samples))
        return self._decide(samples, *self._scale(contacts))

    @staticmethod
    def _scale(contacts):
        """(real size compared with the typical one, its relative error)."""
        below, expected = np.array(contacts).T
        total = np.sum(expected**2)
        ratio = np.sum(below * expected) / total
        if ratio < 0.3:
            return 1.0, 1.0  # not on the road: no usable scale
        spread = np.sum((below - ratio * expected) ** 2) / (len(below) - 1)
        return float(1 / ratio), float(np.sqrt(spread / total) / ratio)

    def _measure(self, track, travelled, size, horizon_offset_px):
        cfg, (width, height) = self._cfg, size
        x1, y1, x2, y2 = track.box
        if (track.label not in HEIGHTS or y2 - y1 < 4 or min(x1, y1) < cfg.edge_px
                or x2 > width - cfg.edge_px or y2 > height - cfg.edge_px):
            return None  # a box cut by the edge has the wrong size
        focal = self._geometry.focal_px(width)
        range_m = focal * HEIGHTS[track.label] / (y2 - y1)
        if range_m > cfg.max_range_m:
            return None
        return _Sample(track.last_seen, travelled, range_m,
                       ((x1 + x2) / 2 - self._geometry.ahead_px(width)) / focal * range_m
                       + self._geometry.offset_m,
                       (x2 - x1) / 2 / focal * range_m, range_m / (y2 - y1),
                       y2 - self._geometry.horizon * height - horizon_offset_px,
                       focal * self._geometry.height_m / range_m,
                       float(np.log((y2 - y1) / max(x2 - x1, 1.0))))

    def _decide(self, samples, scale, scale_error) -> Sighting:
        cfg = self._cfg
        s, z, across, half = np.array(
            [(a.travelled, a.range_m, a.across_m, a.half_width_m) for a in samples]).T
        z, across, half = z * scale, across * scale, half * scale
        # One pixel changes the distance by an amount that grows with its square.
        # The second pass weights by the fitted distance, not the noisy one.
        expected = z
        for _ in range(2):
            weight = 1 / np.maximum(expected, 2.0) ** 4
            mean_s, mean_z = np.average(s, weights=weight), np.average(z, weights=weight)
            spread = np.sum(weight * (s - mean_s) ** 2)
            slope = np.sum(weight * (s - mean_s) * (z - mean_z)) / spread
            expected = mean_z + slope * (s - mean_s)
        variance = np.sum(weight * (z - expected) ** 2) / (len(s) - 2)
        # A few lucky samples can agree by chance, so never claim to be more
        # accurate than the detector's boxes allow.
        per_pixel = scale * np.array([a.metres_per_pixel for a in samples]) / z**2
        variance = max(variance, (cfg.box_error_px * per_pixel.mean()) ** 2)
        error = float(np.hypot(np.sqrt(variance / spread), slope * scale_error))
        range_now = float(max(mean_z + slope * (s[-1] - mean_s), 0.0))
        middle = float(np.average(across, weights=weight))
        gap = abs(middle) - float(np.average(half, weights=weight))
        closing = float(-slope)
        if error > cfg.max_error:
            motion, reason = Motion.UNKNOWN, "NOISY"
        elif abs(closing - 1) + error <= cfg.tolerance:
            motion, reason = Motion.STATIONARY, "CLOSES_AT_BIKE_SPEED"
        elif abs(closing - 1) >= 1.4 * cfg.tolerance:
            motion, reason = Motion.MOVING, "MOVES_ON_ITS_OWN"
        else:
            motion, reason = Motion.UNKNOWN, "BORDERLINE"
        return Sighting(motion, reason, len(s), closing, error, range_now, middle,
                        gap < cfg.path_half_width_m)


class ShakeEstimator:
    """Follows the horizon as the bike pitches, from how distant things move.

    Offsets are relative to the average, because small errors add up over time.
    """

    def __init__(self, geometry: CameraGeometry, settle_s=2.0):
        self._geometry, self._settle = geometry, settle_s
        self.reset()

    def reset(self):
        self._previous = self._time = None
        self.offset_px = 0.0
        self.rolled_deg = 0.0  # since the frame before
        self.measured = False

    def update(self, image, now) -> None:
        grey = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        previous, before = self._previous, self._time
        self._previous, self._time = grey, now
        self.measured = False
        if previous is None or previous.shape != grey.shape:
            return
        height, width = grey.shape
        horizon = self._geometry.horizon * height
        mask = np.zeros_like(grey)
        mask[max(0, int(horizon - 0.3 * height)):int(horizon + 0.05 * height)] = 255
        points = cv2.goodFeaturesToTrack(previous, 150, 0.01, 6, mask=mask)
        if points is None or len(points) < 8:
            return
        moved, ok, _ = cv2.calcOpticalFlowPyrLK(
            previous, grey, points, None, winSize=(21, 21), maxLevel=3)
        ok = ok.ravel() == 1
        if ok.sum() < 8:
            return
        # Shift, rotation and growth together. Growth is the bike moving forward.
        centre = np.array([width / 2, horizon])
        fit, _ = cv2.estimateAffinePartial2D(
            points[ok].reshape(-1, 2) - centre, moved[ok].reshape(-1, 2) - centre,
            method=cv2.RANSAC, ransacReprojThreshold=2.0)
        if fit is None:
            return
        self.measured = True
        self.rolled_deg = float(np.degrees(np.arctan2(fit[1, 0], fit[0, 0])))
        self.offset_px = (self.offset_px + float(fit[1, 2])) * float(
            np.exp(-(now - before) / self._settle))
