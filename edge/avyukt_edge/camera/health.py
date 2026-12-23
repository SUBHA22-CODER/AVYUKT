"""Camera and stream health.

Health answers "can this feed be trusted?", never "is the road clear?".

Two ambiguities are reported rather than guessed:

* A static scene can look like a frozen feed. FROZEN therefore needs a long run
  of unchanged frames on a connection that previously showed live change.
  Without that earlier evidence the state stays DEGRADED.
* A covered lens and very dense fog can both produce a nearly uniform image, so
  that is DEGRADED with LOW_DETAIL, not OBSTRUCTED.
"""

import threading
from collections import deque
from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np

from .config import HealthConfig


class CameraState(str, Enum):
    UNKNOWN = "UNKNOWN"
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    DISCONNECTED = "DISCONNECTED"
    FROZEN = "FROZEN"
    UNDEREXPOSED = "UNDEREXPOSED"
    OVEREXPOSED = "OVEREXPOSED"


@dataclass(frozen=True)
class HealthSnapshot:
    state: CameraState
    reasons: tuple[str, ...]
    last_frame_age_s: float | None
    received_fps: float | None
    brightness: float | None
    contrast: float | None
    sharpness: float | None  # informational: fog also lowers it
    reconnects: int
    malformed_frames: int

    @property
    def usable(self) -> bool:
        """Whether camera-derived hazard events may be created."""
        return self.state is CameraState.ONLINE


# Enough changed frames to believe that a connection was really live.
_MIN_LIVE_CHANGES = 3
_ANALYSIS_WIDTH = 320


class HealthMonitor:
    """Thread-safe. All times are seconds on one clock chosen by the caller."""

    def __init__(self, config: HealthConfig | None = None):
        self._cfg = config or HealthConfig()
        self._lock = threading.Lock()
        self._connections = 0
        self._malformed = 0
        self._down_reason: str | None = None
        self._last_frame: float | None = None
        self._reset_connection(None)

    def _reset_connection(self, now):
        self._connected_at = now
        self._arrivals: deque[float] = deque()
        self._previous = None
        self._live_changes = 0
        self._unchanged_since = None
        self._fault_since: dict[str, float] = {}
        self._metrics = (None, None, None)

    def connected(self, now: float) -> None:
        with self._lock:
            self._connections += 1
            self._down_reason = None
            self._reset_connection(now)

    def disconnected(self, reason: str) -> None:
        with self._lock:
            self._down_reason = reason
            self._reset_connection(None)

    def malformed(self) -> None:
        with self._lock:
            self._malformed += 1

    def frame_received(self, now: float) -> None:
        """Record arrival of any valid frame, sampled or not."""
        with self._lock:
            self._last_frame = now
            self._arrivals.append(now)
            self._trim(now)

    def analyse(self, image: np.ndarray, now: float) -> None:
        """Update image checks from a sampled frame."""
        # Striding keeps sensor noise, which averaging would remove. That noise
        # is what separates a live static scene from a frozen feed.
        step = max(1, image.shape[1] // _ANALYSIS_WIDTH)
        grey = cv2.cvtColor(image[::step, ::step].copy(), cv2.COLOR_BGR2GRAY)
        brightness, contrast = float(grey.mean()), float(grey.std())
        sharpness = float(cv2.Laplacian(grey, cv2.CV_64F).var())
        cfg = self._cfg
        dark = np.mean(grey <= cfg.dark_level) >= cfg.dark_fraction
        bright = np.mean(grey >= cfg.bright_level) >= cfg.bright_fraction
        faults = {
            "UNDEREXPOSED": dark,
            "OVEREXPOSED": bright,
            "LOW_DETAIL": contrast < cfg.min_contrast and not (dark or bright),
        }
        with self._lock:
            self._metrics = (brightness, contrast, sharpness)
            for name, present in faults.items():
                if present:
                    self._fault_since.setdefault(name, now)
                else:
                    self._fault_since.pop(name, None)
            self._check_change(grey, now)

    def _check_change(self, grey, now):
        previous, self._previous = self._previous, grey
        if previous is None or previous.shape != grey.shape:
            self._unchanged_since = None
        elif float(cv2.absdiff(previous, grey).mean()) > self._cfg.freeze_epsilon:
            self._live_changes += 1
            self._unchanged_since = None
        elif self._unchanged_since is None:
            self._unchanged_since = now

    def _trim(self, now):
        while self._arrivals and now - self._arrivals[0] > self._cfg.fps_window_s:
            self._arrivals.popleft()

    def _fps(self, now):
        """Received rate, or None until one full window has been observed."""
        self._trim(now)
        window = self._cfg.fps_window_s
        if self._connected_at is None or now - self._connected_at < window:
            return None
        return len(self._arrivals) / window

    def snapshot(self, now: float) -> HealthSnapshot:
        with self._lock:
            age = None if self._last_frame is None else max(0.0, now - self._last_frame)
            fps = self._fps(now)
            state, reasons = self._classify(now, age, fps)
            return HealthSnapshot(
                state, reasons, age, fps, *self._metrics,
                reconnects=max(0, self._connections - 1),
                malformed_frames=self._malformed,
            )

    def _classify(self, now, age, fps):
        cfg = self._cfg
        if self._down_reason is not None:
            return CameraState.DISCONNECTED, (self._down_reason,)
        if self._connected_at is None:
            return CameraState.UNKNOWN, ("NOT_STARTED",)
        if not self._arrivals and (age is None or self._last_frame < self._connected_at):
            if now - self._connected_at > cfg.stale_timeout_s:
                return CameraState.DISCONNECTED, ("NO_FRAMES",)
            return CameraState.UNKNOWN, ("WAITING_FOR_FRAMES",)
        if age > cfg.stale_timeout_s:
            return CameraState.DISCONNECTED, ("STALE_FRAMES",)

        held = [
            name for name, since in self._fault_since.items()
            if now - since >= cfg.quality_hold_s
        ]
        # A black or white image is unchanged for an obvious reason, so exposure
        # is reported ahead of freezing.
        for state in (CameraState.UNDEREXPOSED, CameraState.OVEREXPOSED):
            if state.value in held:
                return state, (state.value,)

        reasons = held
        if self._unchanged_since is not None:
            unchanged = now - self._unchanged_since
            if (
                unchanged >= cfg.freeze_confirm_s
                and self._live_changes >= _MIN_LIVE_CHANGES
            ):
                return CameraState.FROZEN, ("UNCHANGED_FRAMES",)
            if unchanged >= cfg.freeze_suspect_s:
                reasons.append("UNCHANGED_FRAMES")
        if fps is not None and fps < cfg.min_fps:
            reasons.append("LOW_FPS")
        if reasons:
            return CameraState.DEGRADED, tuple(reasons)
        return CameraState.ONLINE, ()
