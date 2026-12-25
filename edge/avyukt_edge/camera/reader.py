"""Live camera reader (threaded) and deterministic replay of recorded clips."""

import logging
import random
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timezone

import cv2
import numpy as np

from .config import CameraConfig
from .frames import Frame, FrameQueue
from .health import HealthMonitor, HealthSnapshot
from .sources import FrameSource, SourceDisconnected, SourceEnded, VideoFileSource

log = logging.getLogger(__name__)


def is_valid_image(image) -> bool:
    return (
        isinstance(image, np.ndarray)
        and image.dtype == np.uint8
        and image.ndim == 3
        and image.shape[2] == 3
        and image.size > 0
    )


def _limit_width(image, max_width):
    height, width = image.shape[:2]
    if width <= max_width:
        return image
    size = (max_width, max(1, round(height * max_width / width)))
    return cv2.resize(image, size, interpolation=cv2.INTER_AREA)


class _Sampler:
    """Selects frames at a target rate without drifting from the schedule."""

    def __init__(self, fps):
        self._interval = 1.0 / fps
        self._next = None

    def due(self, now) -> bool:
        # The tolerance absorbs rounding in container timestamps.
        if self._next is not None and now < self._next - 0.002:
            return False
        if self._next is None or now - self._next > self._interval:
            self._next = now
        self._next += self._interval
        return True


class CameraReader:
    """Reads a source on a background thread and reconnects when it is lost.

    Every frame is read, so the network buffer cannot build up lag, but only
    sampled frames are analysed and queued.
    """

    def __init__(self, source: FrameSource, config: CameraConfig | None = None):
        self._source = source
        self._cfg = config or CameraConfig()
        self._health = HealthMonitor(self._cfg.health)
        self._queue = FrameQueue(self._cfg.queue_size)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._seq = 0
        self._connection_id = 0

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("a CameraReader can only be started once")
        self._thread = threading.Thread(target=self._run, name="camera", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> bool:
        """Stop reading. Returns False if the thread is still blocked in a read."""
        self._stop.set()
        self._queue.close()
        if self._thread is None:
            return True
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.stop()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def dropped_frames(self) -> int:
        return self._queue.dropped

    def get_frame(self, timeout: float = 1.0) -> Frame | None:
        """Next sufficiently fresh frame, or None if there is not one in time."""
        return self._queue.get(timeout, self._cfg.max_frame_age_s)

    def health(self) -> HealthSnapshot:
        # Computed at call time, so a hung read still shows up as stale.
        return self._health.snapshot(time.monotonic())

    def _run(self):
        delay = self._cfg.backoff_initial_s
        reason = "STOPPED"
        try:
            while not self._stop.is_set():
                stable = False
                try:
                    self._source.open()
                    self._connection_id += 1
                    self._health.connected(time.monotonic())
                    log.info("camera connected: %s", self._source)
                    stable = self._read_until_stopped_or_lost()
                except SourceEnded:
                    reason = "SOURCE_ENDED"
                    log.info("camera source ended: %s", self._source)
                    return
                except SourceDisconnected as exc:
                    log.warning("camera disconnected: %s", exc)
                except Exception:
                    # An adapter bug must not silently end monitoring.
                    log.exception("camera source failed unexpectedly")
                finally:
                    self._source.close()
                if self._stop.is_set():
                    return
                self._health.disconnected("CONNECTION_LOST")
                # Frames from before the loss must not be treated as current.
                self._queue.clear()
                if stable:
                    delay = self._cfg.backoff_initial_s
                self._stop.wait(delay * random.uniform(0.5, 1.0))
                delay = min(delay * 2, self._cfg.backoff_max_s)
        finally:
            self._health.disconnected(reason)
            self._queue.close()

    def _read_until_stopped_or_lost(self) -> bool:
        """Read one connection. Returns whether it had been stable."""
        cfg = self._cfg
        sampler = _Sampler(cfg.sample_fps)
        first_frame = None
        last_frame = 0.0
        malformed = number = 0
        while not self._stop.is_set():
            try:
                image = self._source.read()
            except SourceDisconnected as exc:
                log.warning("camera disconnected: %s", exc)
                break
            now = time.monotonic()
            number += 1
            if not is_valid_image(image):
                self._health.malformed()
                malformed += 1
                if malformed >= cfg.max_consecutive_malformed:
                    log.warning("too many malformed frames; reconnecting")
                    break
                continue
            malformed = 0
            last_frame = now
            first_frame = now if first_frame is None else first_frame
            self._health.frame_received(now)
            if sampler.due(now):
                image = _limit_width(image, cfg.max_width)
                self._health.analyse(image, now)
                self._queue.put(Frame(
                    image, self._seq, now, datetime.now(timezone.utc),
                    self._connection_id, number, getattr(self._source, "media_time", None),
                ))
                self._seq += 1
        return first_frame is not None and last_frame - first_frame >= cfg.stable_after_s


def replay(
    source: VideoFileSource, config: CameraConfig | None = None
) -> Iterator[tuple[Frame, HealthSnapshot]]:
    """Yield every sampled frame of a clip with the health at that moment.

    Uses media time and no threads or dropping, so results are repeatable and do
    not depend on machine speed.
    """
    cfg = config or CameraConfig()
    health = HealthMonitor(cfg.health)
    sampler = _Sampler(cfg.sample_fps)
    seq = 0
    source.open()
    try:
        health.connected(0.0)
        while True:
            try:
                image = source.read()
            except SourceEnded:
                return
            now = source.media_time
            if not is_valid_image(image):
                health.malformed()
                continue
            health.frame_received(now)
            if sampler.due(now):
                image = _limit_width(image, cfg.max_width)
                health.analyse(image, now)
                yield Frame(image, seq, now, None, 1), health.snapshot(now)
                seq += 1
    finally:
        source.close()
