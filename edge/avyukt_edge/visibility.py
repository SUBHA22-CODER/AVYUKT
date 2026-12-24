"""Relative visibility compared with a clear-weather reference of the same view.

Fog scales local contrast down roughly in proportion to how much light still
gets through, so each image block is compared with the same block in the
reference and the median ratio is the score. The median keeps passing vehicles,
which cover only a few blocks, from dominating.

The result is a relative class, never a distance. Without a reference, or when
the picture may be bad for another reason, the class is UNKNOWN.
"""

import json
from collections import deque
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import cv2
import numpy as np

_WIDTH = 320
_BLOCK = 16
_MIN_REFERENCE_STD = 4.0
_MIN_BLOCKS = 8


class VisibilityClass(str, Enum):
    CLEAR = "CLEAR"
    REDUCED = "REDUCED"
    SEVERE = "SEVERE"
    UNKNOWN = "UNKNOWN"


class Trend(str, Enum):
    IMPROVING = "IMPROVING"
    STABLE = "STABLE"
    DETERIORATING = "DETERIORATING"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class VisibilityConfig:
    """Thresholds are uncalibrated starting points, version 'visibility-0.1'."""

    clear_above: float = 0.60
    severe_below: float = 0.30
    hysteresis: float = 0.04
    smoothing_s: float = 6.0
    min_samples: int = 5
    trend_window_s: float = 20.0
    trend_min_s: float = 8.0
    trend_per_s: float = 0.006
    # Fog lowers contrast and gradient alike. Gradient falling further means
    # defocus: blurred test images gave ratios of 0.8 or less, drawn fog 1.0.
    blur_ratio: float = 0.8
    # Darker than this fraction of the reference: the reference does not apply.
    min_brightness_ratio: float = 0.4

    def __post_init__(self):
        if not 0 < self.severe_below < self.clear_above < 1:
            raise ValueError("need 0 < severe_below < clear_above < 1")
        if self.smoothing_s <= 0 or self.min_samples < 1 or self.trend_window_s <= 0:
            raise ValueError("visibility windows must be positive")


@dataclass(frozen=True)
class VisibilityResult:
    visibility: VisibilityClass
    trend: Trend
    score: float | None
    confidence: float  # heuristic, not a probability
    reason: str


def _measure(image):
    """Per-block contrast, gradient and brightness."""
    height = max(_BLOCK, round(image.shape[0] * _WIDTH / image.shape[1]))
    grey = cv2.cvtColor(
        cv2.resize(image, (_WIDTH, height), interpolation=cv2.INTER_AREA),
        cv2.COLOR_BGR2GRAY,
    )
    grey = cv2.GaussianBlur(grey, (3, 3), 0).astype(np.float32)
    gradient = cv2.magnitude(
        cv2.Sobel(grey, cv2.CV_32F, 1, 0), cv2.Sobel(grey, cv2.CV_32F, 0, 1)
    )
    rows, cols = height // _BLOCK, _WIDTH // _BLOCK

    def blocks(a):
        a = a[: rows * _BLOCK, : cols * _BLOCK]
        return a.reshape(rows, _BLOCK, cols, _BLOCK).swapaxes(1, 2).reshape(rows, cols, -1)

    tiles = blocks(grey)
    return tiles.std(2), blocks(gradient).mean(2), tiles.mean(2)


def polygon_mask(polygon, width, height):
    """Mask of a polygon given in 0-1 image coordinates."""
    mask = np.zeros((height, width), np.uint8)
    points = np.round(np.array(polygon) * (width - 1, height - 1)).astype(np.int32)
    cv2.fillPoly(mask, [points], 1)
    return mask


@dataclass(frozen=True, eq=False)
class VisibilityReference:
    contrast: np.ndarray
    gradient: np.ndarray
    brightness: np.ndarray
    used: np.ndarray  # blocks inside the region that have texture to compare

    @classmethod
    def from_images(cls, images, region=None):
        measured = [_measure(image) for image in images]
        if len(measured) < 10:
            raise ValueError("calibration needs at least 10 clear frames")
        contrast, gradient, brightness = (
            np.median(np.stack(part), axis=0) for part in zip(*measured, strict=True)
        )
        used = contrast >= _MIN_REFERENCE_STD
        if region:
            rows, cols = used.shape
            used &= polygon_mask(region, cols, rows).astype(bool)
        if used.sum() < _MIN_BLOCKS:
            raise ValueError("the view has too little texture to use as a reference")
        return cls(contrast, gradient, brightness, used)

    def save(self, path):
        Path(path).write_text(json.dumps(
            {k: np.round(v.astype(float), 3).tolist() for k, v in self.__dict__.items()}
        ))

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text())
        arrays = {k: np.array(data[k], float) for k in cls.__dataclass_fields__}
        arrays["used"] = arrays["used"].astype(bool)
        return cls(**arrays)


class VisibilityAnalyser:
    VERSION = "visibility-0.1"

    def __init__(self, config=None, reference: VisibilityReference | None = None):
        self._cfg = config or VisibilityConfig()
        self._ref = reference
        self._class: VisibilityClass | None = None
        self._abrupt = False
        self._clear_history()

    def _clear_history(self):
        self._recent = deque()  # (time, contrast ratio, gradient ratio)
        self._trend = deque()  # (time, smoothed score)

    def interrupted(self, reason: str) -> VisibilityResult:
        """The camera cannot be used. Old samples must not carry over."""
        self._clear_history()
        return self._unknown(reason)

    @staticmethod
    def _unknown(reason, score=None):
        return VisibilityResult(VisibilityClass.UNKNOWN, Trend.UNKNOWN, score, 0.0, reason)

    def update(self, image, now: float, low_detail: bool = False) -> VisibilityResult:
        ref, cfg = self._ref, self._cfg
        if ref is None:
            return self._unknown("NOT_CALIBRATED")
        contrast, gradient, brightness = _measure(image)
        if contrast.shape != ref.contrast.shape:
            return self._unknown("REFERENCE_MISMATCH")
        used = ref.used
        light = float(np.median(brightness[used] / np.maximum(ref.brightness[used], 1)))
        if light < cfg.min_brightness_ratio:
            return self.interrupted("LIGHTING_CHANGED")
        # A dimmer scene loses contrast in proportion, with no fog involved.
        gain = 1 / min(light, 1.0)
        contrast_ratio = float(np.median(contrast[used] / ref.contrast[used])) * gain
        gradient_ratio = gain * float(
            np.median(gradient[used] / np.maximum(ref.gradient[used], 1e-3))
        )

        self._recent.append((now, contrast_ratio, gradient_ratio))
        while now - self._recent[0][0] > cfg.smoothing_s:
            self._recent.popleft()
        if len(self._recent) < cfg.min_samples:
            return self._unknown("COLLECTING_SAMPLES")
        _, ratios, gradients = np.array(self._recent).T
        score = float(np.clip(np.median(ratios), 0, 1))
        self._trend.append((now, score))
        while now - self._trend[0][0] > cfg.trend_window_s:
            self._trend.popleft()

        if np.median(gradients) < cfg.blur_ratio * score:
            return self._unknown("POSSIBLE_BLUR", score)

        label = self._classify(score)
        # Fog thickens through REDUCED. A straight drop from CLEAR to SEVERE is
        # more like a covered lens, and stays UNKNOWN until detail returns.
        if label is VisibilityClass.SEVERE and (
            self._class is VisibilityClass.CLEAR or (self._class is None and low_detail)
        ):
            self._abrupt = True
        elif label is not VisibilityClass.SEVERE:
            self._abrupt = False
        if self._abrupt:
            return self._unknown("ABRUPT_DROP", score)
        self._class = label

        agreement = np.mean([self._raw_class(r) is self._raw_class(score) for r in ratios])
        spread = min(1.0, abs(score - float(np.median(gradients))))
        confidence = round(float(agreement * (1 - 0.5 * spread)), 3)
        return VisibilityResult(
            label, self._trend_label(), score, confidence, f"contrast_ratio={score:.2f}"
        )

    def _raw_class(self, score):
        if score >= self._cfg.clear_above:
            return VisibilityClass.CLEAR
        if score < self._cfg.severe_below:
            return VisibilityClass.SEVERE
        return VisibilityClass.REDUCED

    def _classify(self, score):
        """Raw class, but the current one holds within the hysteresis band."""
        margin = self._cfg.hysteresis
        if self._class is not None and self._class in (
            self._raw_class(score - margin), self._raw_class(score + margin)
        ):
            return self._class
        return self._raw_class(score)

    def _trend_label(self):
        times, scores = np.array(self._trend).T
        if times[-1] - times[0] < self._cfg.trend_min_s:
            return Trend.UNKNOWN
        slope = np.polyfit(times - times[0], scores, 1)[0]
        if slope > self._cfg.trend_per_s:
            return Trend.IMPROVING
        if slope < -self._cfg.trend_per_s:
            return Trend.DETERIORATING
        return Trend.STABLE
