"""How fast this node really works and how warm its processor is. For the heartbeat."""

import platform
import statistics
from collections import deque
from pathlib import Path

WINDOW_S = 10.0


class Workload:
    """Finished pictures of the last seconds. Times are on the camera's clock."""

    def __init__(self):
        self._done = deque(maxlen=1000)  # (finished, seconds since the picture arrived)
        self._first = None

    def finished(self, now: float, arrived: float) -> None:
        self._first = now if self._first is None else self._first
        self._done.append((now, now - arrived))

    def _recent(self, now):
        return [delay for at, delay in list(self._done) if now - at <= WINDOW_S]

    def rate(self, now: float) -> float | None:
        """Pictures analysed a second. None before the first, 0 when they stopped."""
        if self._first is None:
            return None
        # The first seconds must not look slow, one second is the least to divide by.
        return round(len(self._recent(now)) / min(WINDOW_S, max(now - self._first, 1.0)), 2)

    def delay_ms(self, now: float) -> float | None:
        """Median from a picture's arrival here to its result. The phone's and the
        network's delay before that is not included."""
        delays = self._recent(now)
        return round(statistics.median(delays) * 1000, 1) if delays else None


def machine_name(model: Path = Path("/proc/device-tree/model")) -> str:
    """The computer this really runs on, so that a laptop's speed is never taken for the
    board's."""
    try:
        name = model.read_text(encoding="utf-8", errors="replace").strip("\0 \n")
    except OSError:
        name = ""
    if name == "Arduino SA,Imola":  # what the UNO Q calls itself
        return "Arduino UNO Q"
    return name[:80] or f"{platform.system() or 'Unknown'} computer"


def chip_temperature(folder: Path = Path("/sys/class/thermal")) -> float | None:
    """The hottest sensor inside the processor in °C, or None if there is none.
    The BMP280 is never used for this: it measures the air."""
    values = []
    for zone in folder.glob("thermal_zone*/temp"):
        try:
            values.append(int(zone.read_text()) / 1000)
        except (OSError, ValueError):
            continue
    return round(max(values), 1) if values else None
