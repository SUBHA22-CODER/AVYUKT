"""Camera settings.

The health thresholds are starting points checked only against synthetic
frames. Recalibrate them on real footage from the installed camera.
"""

from dataclasses import dataclass, field, fields


def _require_positive(obj, *names):
    for name in names:
        if getattr(obj, name) <= 0:
            raise ValueError(f"{name} must be > 0")


@dataclass(frozen=True)
class HealthConfig:
    # No frame for this long means DISCONNECTED.
    stale_timeout_s: float = 3.0
    # Unchanged frames for this long mean DEGRADED, then FROZEN (see health.py).
    freeze_suspect_s: float = 5.0
    freeze_confirm_s: float = 15.0
    # Mean absolute grey-level difference at or below which frames are "unchanged".
    freeze_epsilon: float = 0.05
    # An image-quality fault must persist this long before it is reported.
    quality_hold_s: float = 2.0
    dark_level: int = 15
    dark_fraction: float = 0.95
    bright_level: int = 250
    bright_fraction: float = 0.60
    # Grey-level standard deviation below which a frame has almost no detail.
    min_contrast: float = 4.0
    # Received frame rate below which the stream is DEGRADED.
    min_fps: float = 1.0
    fps_window_s: float = 5.0

    def __post_init__(self):
        _require_positive(self, *(f.name for f in fields(self)))
        if self.freeze_confirm_s <= self.freeze_suspect_s:
            raise ValueError("freeze_confirm_s must exceed freeze_suspect_s")
        for name in ("dark_fraction", "bright_fraction"):
            if getattr(self, name) > 1:
                raise ValueError(f"{name} must be <= 1")


@dataclass(frozen=True)
class CameraConfig:
    sample_fps: float = 5.0
    # Frames wider than this are downscaled; aspect ratio is kept.
    max_width: int = 1280
    queue_size: int = 4
    # Queued frames older than this are discarded instead of being processed.
    max_frame_age_s: float = 2.0
    backoff_initial_s: float = 1.0
    backoff_max_s: float = 30.0
    # Backoff resets only after a connection has delivered frames this long.
    stable_after_s: float = 10.0
    max_consecutive_malformed: int = 10
    health: HealthConfig = field(default_factory=HealthConfig)

    def __post_init__(self):
        _require_positive(
            self, *(f.name for f in fields(self) if f.name != "health")
        )
        if self.backoff_max_s < self.backoff_initial_s:
            raise ValueError("backoff_max_s must be >= backoff_initial_s")
