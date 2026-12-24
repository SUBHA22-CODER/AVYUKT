"""Visibility from a moving bike, without a saved picture of clear weather.

In fog the road fades towards the brightness of the sky the farther away it is.
In clear weather it does not. The analyser reads the road's brightness at several
distances and measures how fast that difference disappears.

Blur hardly changes brightness, so it needs no separate check here.

The result is a relative class, never a distance in metres: the thresholds were
chosen on simulated fog and have not been calibrated on real roads.
"""

from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

from .motion import CameraGeometry
from .visibility import Trend, VisibilityClass, VisibilityResult

_WIDTH, _HEIGHT = 320, 180


@dataclass(frozen=True)
class HazeConfig:
    reduced_above: float = 0.010  # share of contrast lost per metre
    severe_above: float = 0.039
    hysteresis: float = 0.10  # of the threshold
    smoothing_s: float = 5.0
    min_samples: int = 4
    near_m: float = 5.0
    far_m: float = 60.0
    min_sky: float = 60.0
    min_difference: float = 6.0  # grey levels between road and sky
    # Glare gives UNKNOWN. A larger area or share makes the check less sensitive: fewer
    # foggy pictures are lost to a lamp, and more lamps are taken for fog.
    glare_check: bool = True
    glare_brightness: float = 6.0  # grey levels brighter than the sky
    glare_min_area: float = 0.02  # of the picture
    glare_soft_share: float = 0.33  # of the outline, 0 to 1

    def __post_init__(self):
        if not isinstance(self.glare_check, bool):
            raise ValueError("glare_check must be true or false")
        if not 0 < self.reduced_above < self.severe_above:
            raise ValueError("need 0 < reduced_above < severe_above")
        if self.smoothing_s <= 0 or self.min_samples < 1 or not 0 < self.near_m < self.far_m:
            raise ValueError("haze windows and distances must be positive and in order")
        if not (self.glare_brightness > 0 and 0 < self.glare_min_area < 1
                and 0 < self.glare_soft_share < 1):
            raise ValueError("glare limits are out of range")


class HazeAnalyser:
    VERSION = "haze-0.2"

    def __init__(self, geometry: CameraGeometry, config: HazeConfig | None = None):
        self._geometry, self._cfg = geometry, config or HazeConfig()
        self._class = None
        self._recent = deque()

    def interrupted(self, reason) -> VisibilityResult:
        self._recent.clear()
        self._class = None
        return self._unknown(reason)

    @staticmethod
    def _unknown(reason, score=None):
        return VisibilityResult(VisibilityClass.UNKNOWN, Trend.UNKNOWN, score, 0.0, reason)

    def update(self, image, now, horizon_offset_px=0.0) -> VisibilityResult:
        """horizon_offset_px is how far the horizon has moved down in this frame."""
        cfg = self._cfg
        loss, reason = self.measure(image, horizon_offset_px)
        if loss is None:
            return self.interrupted(reason)
        self._recent.append((now, loss))
        while now - self._recent[0][0] > cfg.smoothing_s:
            self._recent.popleft()
        if len(self._recent) < cfg.min_samples:
            return self._unknown("COLLECTING_SAMPLES")
        values = np.array([v for _, v in self._recent])
        middle = float(np.median(values))
        self._class = self._classify(middle)
        agree = float(np.mean([self._raw(v) is self._class for v in values]))
        # 1 is clear and 0 is dense, like the score of the fixed-camera analyser.
        score = float(np.clip(1 - middle / (2 * cfg.severe_above), 0, 1))
        return VisibilityResult(
            self._class, Trend.UNKNOWN, score, round(agree, 3), f"contrast_loss={middle:.3f}/m")

    def measure(self, image, horizon_offset_px=0.0):
        """(share of contrast lost per metre, None) or (None, reason)."""
        cfg, geometry = self._cfg, self._geometry
        scale = _HEIGHT / image.shape[0]
        grey = cv2.cvtColor(cv2.resize(image, (_WIDTH, _HEIGHT), interpolation=cv2.INTER_AREA),
                            cv2.COLOR_BGR2GRAY).astype(np.float32)
        horizon = geometry.horizon * _HEIGHT + horizon_offset_px * scale
        if not 0.15 * _HEIGHT < horizon < 0.75 * _HEIGHT:
            return None, "HORIZON_NOT_IN_VIEW"
        above = grey[:max(4, int(horizon - 0.12 * _HEIGHT))]
        sky = float(np.percentile(above, 75))
        if sky < cfg.min_sky:
            return None, "TOO_DARK"
        if cfg.glare_check and self._glare(grey, sky, int(horizon)):
            return None, "GLARE"
        # Brightness of the road at each distance. The median ignores lane marks.
        focal = geometry.focal_px(image.shape[1]) * _WIDTH / image.shape[1]
        middle = geometry.ahead_px(image.shape[1]) * _WIDTH / image.shape[1]
        rows = np.arange(int(horizon) + 2, _HEIGHT)
        distance = focal * geometry.height_m / (rows + 0.5 - horizon)
        use = (distance >= cfg.near_m) & (distance <= cfg.far_m)
        rows, distance = rows[use], distance[use]
        if len(rows) < 8:
            return None, "HORIZON_NOT_IN_VIEW"
        road = np.array([
            np.percentile(grey[r, max(0, int(middle - w)):int(middle + w)], 60)
            for r, w in zip(rows, np.maximum(focal * 3.0 / distance, 6), strict=True)])
        difference = sky - road
        base = float(np.median(difference[distance < 9]))
        if base < cfg.min_difference:
            return None, "ROAD_AS_BRIGHT_AS_SKY"
        seen = difference > max(cfg.min_difference / 2, 0.06 * base)
        if seen.sum() < 6:
            return None, "ROAD_NOT_SEEN"
        # The logarithm of the difference falls in a straight line with distance.
        # Median of slopes between pairs, so a vehicle on some rows has little effect.
        x, y = distance[seen], np.log(difference[seen])
        i, j = np.triu_indices(len(x), 1)
        apart = np.abs(x[i] - x[j]) > 3
        if apart.sum() < 6:
            return None, "ROAD_NOT_SEEN"
        i, j = i[apart], j[apart]
        slopes, weights = (y[i] - y[j]) / (x[j] - x[i]), np.abs(x[i] - x[j])
        order = np.argsort(slopes)
        middle = np.searchsorted(np.cumsum(weights[order]), weights.sum() / 2)
        return max(0.0, float(slopes[order][middle])), None

    def _glare(self, grey, sky, horizon) -> bool:
        """Whether a lamp or low sun lights up the road, which looks like fog to measure().

        Fog fades the road towards the brightness of the sky, never beyond it. A white
        vehicle can be brighter too, but it has a sharp outline and a glow has not.
        """
        cfg = self._cfg
        smooth = cv2.blur(grey, (3, 3))
        bright = (smooth > sky + cfg.glare_brightness).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(bright)
        road = np.zeros_like(bright)  # the middle, so that a leaning bike sees no sky in it
        road[horizon + 5:, _WIDTH * 3 // 8:-_WIDTH * 3 // 8] = 1
        slope = cv2.magnitude(cv2.Sobel(smooth, cv2.CV_32F, 1, 0, scale=1 / 8),
                              cv2.Sobel(smooth, cv2.CV_32F, 0, 1, scale=1 / 8))
        for i in range(1, count):
            if stats[i, cv2.CC_STAT_AREA] < cfg.glare_min_area * bright.size:
                continue
            area = (labels == i).astype(np.uint8)
            if (area & road).sum() < 10:  # a bright part of the sky ends at the horizon
                continue
            inner = cv2.erode(area, np.ones((3, 3), np.uint8), borderValue=1)
            outline = slope[area > inner]
            height = float(smooth[area > 0].max()) - sky
            if len(outline) and np.mean(outline < 0.12 * height) > cfg.glare_soft_share:
                return True
        return False

    def _raw(self, loss):
        if loss >= self._cfg.severe_above:
            return VisibilityClass.SEVERE
        return (VisibilityClass.REDUCED if loss >= self._cfg.reduced_above
                else VisibilityClass.CLEAR)

    def _classify(self, loss):
        margin = 1 + self._cfg.hysteresis
        if self._class in (self._raw(loss * margin), self._raw(loss / margin)):
            return self._class
        return self._raw(loss)
