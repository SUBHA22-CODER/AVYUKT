"""Replaceable camera inputs. The pipeline depends only on FrameSource."""

import re
import time
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np


class SourceDisconnected(Exception):
    """The source could not be opened or was lost. Reconnecting may help."""


class SourceEnded(Exception):
    """A finite source finished normally. There is nothing to reconnect to."""


class FrameSource(Protocol):
    def open(self) -> None:
        """Connect, or raise SourceDisconnected."""

    def read(self) -> np.ndarray | None:
        """Return the next frame, or None if this one was malformed.

        Raises SourceDisconnected or SourceEnded.
        """

    def close(self) -> None:
        """Release resources. Safe to call repeatedly."""


def redact_url(url: str) -> str:
    """Hide credentials and query values, which may be tokens, for logging."""
    url = re.sub(r"(?<=://)[^/?#]*@", "***@", url)
    return re.sub(r"\?.*", "?***", url)


class NetworkStreamSource:
    """HTTP (MJPEG) or RTSP stream, such as one from a phone IP-camera app."""

    def __init__(self, url: str, open_timeout_s=5.0, read_timeout_s=5.0):
        if not re.match(r"(https?|rtsps?)://", url, re.IGNORECASE):
            raise ValueError("camera URL must start with http(s):// or rtsp(s)://")
        self._url = url
        self._params = [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, int(open_timeout_s * 1000),
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, int(read_timeout_s * 1000),
        ]
        self._cap = None

    def __str__(self):
        return redact_url(self._url)

    def open(self) -> None:
        self.close()
        cap = cv2.VideoCapture(self._url, cv2.CAP_FFMPEG, self._params)
        if not cap.isOpened():
            cap.release()
            raise SourceDisconnected(f"could not open {self}")
        self._cap = cap

    def read(self) -> np.ndarray | None:
        if self._cap is None:
            raise SourceDisconnected("source is not open")
        ok, image = self._cap.read()
        if not ok:
            raise SourceDisconnected(f"lost {self}")
        return image

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class VideoFileSource:
    """Recorded clip. With realtime=True, read() is paced like a live camera.

    With loop=True the end of the clip looks like a lost connection, so the
    reader reconnects and nothing carries over from one pass to the next.
    """

    def __init__(self, path: str | Path, realtime: bool = False, loop: bool = False):
        self._path = Path(path)
        self._realtime = realtime
        self._loop = loop
        self._cap = None
        self.media_time = 0.0  # position of the last frame read, in seconds

    def __str__(self):
        return self._path.name

    def open(self) -> None:
        self.close()
        cap = cv2.VideoCapture(str(self._path))
        if not cap.isOpened():
            cap.release()
            raise SourceDisconnected(f"could not open {self}")
        self._cap = cap
        fps = cap.get(cv2.CAP_PROP_FPS)
        self._frame_interval = 1.0 / fps if 0 < fps <= 1000 else 1.0 / 30
        self._index = 0
        self.media_time = 0.0
        self._started = time.monotonic()

    def read(self) -> np.ndarray | None:
        if self._cap is None:
            raise SourceDisconnected("source is not open")
        ok, image = self._cap.read()
        if not ok:
            if self._loop:
                raise SourceDisconnected(f"restarting {self}")
            raise SourceEnded(f"end of {self}")
        if self._index:
            # Phone clips often have a variable frame rate, so prefer the
            # container's timestamps when they advance.
            position = self._cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if position > self.media_time:
                self.media_time = position
            else:
                self.media_time += self._frame_interval
        self._index += 1
        if self._realtime:
            delay = self._started + self.media_time - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        return image

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
