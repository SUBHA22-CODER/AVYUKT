"""Frame record and the bounded queue between the reader and its consumer."""

import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime

import numpy as np


@dataclass(frozen=True, eq=False)
class Frame:
    image: np.ndarray  # BGR, uint8
    seq: int
    # Seconds on the pipeline clock: monotonic when live, media time in replay.
    timestamp: float
    # UTC time this node received the frame. This is not the capture time: phone
    # and network delay are not measured. None in replay.
    received_at: datetime | None
    # Increments on every reconnect, so trackers know when to reset.
    connection_id: int
    # Recorded files: how many pictures were read so far, and this one's place in seconds.
    number: int = 0
    media_time: float | None = None


class FrameQueue:
    """Bounded FIFO that drops the oldest frame when full."""

    def __init__(self, maxsize: int, clock=time.monotonic):
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        self._items: deque[Frame] = deque()
        self._maxsize = maxsize
        self._clock = clock
        self._cond = threading.Condition()
        self._closed = False
        self.dropped = 0  # overflowed, expired or cleared before being consumed

    def put(self, frame: Frame) -> None:
        with self._cond:
            if len(self._items) >= self._maxsize:
                self._items.popleft()
                self.dropped += 1
            self._items.append(frame)
            self._cond.notify()

    def get(self, timeout: float, max_age: float | None = None) -> Frame | None:
        """Return the next frame no older than max_age, or None."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                while self._items:
                    frame = self._items.popleft()
                    if max_age is None or self._clock() - frame.timestamp <= max_age:
                        return frame
                    self.dropped += 1
                remaining = deadline - time.monotonic()
                if self._closed or remaining <= 0:
                    return None
                self._cond.wait(remaining)

    def clear(self) -> None:
        with self._cond:
            self.dropped += len(self._items)
            self._items.clear()

    def close(self) -> None:
        """Wake waiting consumers. Frames already queued can still be read."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def __len__(self) -> int:
        with self._cond:
            return len(self._items)
