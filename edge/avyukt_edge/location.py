"""Where the bike is and how fast it is going.

The UNO Q has no GPS, so the values come from the phone. How they get here is a
separate program's job: it writes the latest fix to a small file, the same way
the BMP280 does. If the values are old or odd, there is no fix. Nothing is guessed.
"""

import bisect
import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

EARTH_RADIUS_M = 6_371_000
# Below this a GPS heading is mostly noise. The backend uses the same limit.
MIN_HEADING_SPEED_MPS = 2.5


@dataclass(frozen=True)
class Fix:
    latitude: float
    longitude: float
    accuracy_m: float
    speed_mps: float | None = None
    heading_deg: float | None = None


class LocationSource(Protocol):
    problem: str | None  # why the last read gave no fix: MISSING, STALE, INVALID or JUMPED

    def read(self, now: datetime, clock: float) -> Fix | None:
        """now is UTC time, clock the frame's time in seconds. Must never raise."""

    def restart(self) -> None:
        """The camera connection, or the recorded clip, started again."""


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if low <= value <= high else None  # also refuses NaN


def parse_fix(data) -> Fix | None:
    latitude = _number(data.get("latitude"), -90, 90)
    longitude = _number(data.get("longitude"), -180, 180)
    accuracy = _number(data.get("accuracy_m"), 0.01, 100)
    if None in (latitude, longitude, accuracy):
        return None
    if abs(latitude) < 1e-6 and abs(longitude) < 1e-6:
        return None  # what a receiver without a signal often reports
    speed = _number(data.get("speed_mps"), 0, 70)
    heading = _number(data.get("heading_deg"), 0, 359.9999)
    if speed is None or speed < MIN_HEADING_SPEED_MPS:
        heading = None
    return Fix(latitude, longitude, accuracy, speed, heading)


class LocationFile:
    """Latest fix as JSON: latitude, longitude, accuracy_m, speed_mps, heading_deg, timestamp."""

    MAX_SPEED_MPS = 70
    JUMP_MARGIN_M = 100

    def __init__(self, path, max_age_s=3.0):
        self._path, self._max_age = Path(path), max_age_s
        self.problem = None
        self._last = None  # (time, fix, whether it was a jump) of the latest reading

    def read(self, now, clock):
        fix, self.problem = self._read(now)
        return fix

    def _read(self, now):
        try:
            text = self._path.read_text(encoding="utf-8")
        except OSError:
            return None, "MISSING"
        except ValueError:
            return None, "INVALID"
        try:
            data = json.loads(text)
            time = datetime.fromisoformat(data["timestamp"])
            age, fix = (now - time).total_seconds(), parse_fix(data)
        except (ValueError, KeyError, TypeError, AttributeError):
            return None, "INVALID"
        if not -1 <= age <= self._max_age:
            return None, "STALE"
        if fix is None:
            return None, "INVALID"
        return (None, "JUMPED") if self._jumped(time, fix) else (fix, None)

    def _jumped(self, time, fix) -> bool:
        """Compared with the reading before, right or wrong. So one bad reading
        costs two, and a position that stays is believed again."""
        if self._last is None:
            self._last = (time, fix, False)
        before, old, jumped = self._last
        if (before, old) != (time, fix):
            possible = (self.JUMP_MARGIN_M + old.accuracy_m + fix.accuracy_m
                        + self.MAX_SPEED_MPS * abs((time - before).total_seconds()))
            jumped = distance_between(
                old.latitude, old.longitude, fix.latitude, fix.longitude) > possible
            self._last = (time, fix, jumped)
        return jumped

    def restart(self):
        pass


class RecordedLocation:
    """A list of fixes with "t", seconds from the start of a recorded clip."""

    def __init__(self, source, max_age_s=1.5, start=None):
        """source: a file or a list. start: the clock at "t" 0; None is the first read."""
        rows = source if isinstance(source, list) else json.loads(
            Path(source).read_text(encoding="utf-8"))
        self._rows = sorted(rows, key=lambda row: row["t"])
        self._times = [row["t"] for row in self._rows]
        self._max_age, self._start = max_age_s, start
        self.problem = None

    def read(self, now, clock):
        if self._start is None:
            self._start = clock
        t = clock - self._start
        index = bisect.bisect_right(self._times, t) - 1
        if index < 0 or t - self._times[index] > self._max_age:
            self.problem = "MISSING"
            return None
        fix = parse_fix(self._rows[index])
        self.problem = None if fix else "INVALID"
        return fix

    def restart(self):
        self._start = None


class Odometer:
    """Distance travelled since speed was last unknown."""

    def __init__(self, max_gap_s=2.0):
        self._max_gap = max_gap_s
        self._last = None
        self._distance = 0.0

    def update(self, speed_mps, clock) -> float | None:
        if speed_mps is None:
            self._last = None
            return None
        if self._last is None or clock - self._last[0] > self._max_gap:
            self._distance = 0.0
        else:
            self._distance += (clock - self._last[0]) * (speed_mps + self._last[1]) / 2
        self._last = (clock, speed_mps)
        return self._distance


def position_ahead(latitude, longitude, heading_deg, distance_m):
    """Good for the short distances used here, away from the poles."""
    angle = math.radians(heading_deg)
    north = math.degrees(distance_m * math.cos(angle) / EARTH_RADIUS_M)
    east = math.degrees(distance_m * math.sin(angle) / EARTH_RADIUS_M)
    return latitude + north, longitude + east / math.cos(math.radians(latitude))


def distance_between(latitude1, longitude1, latitude2, longitude2) -> float:
    """Metres, for points close together."""
    north = math.radians(latitude2 - latitude1)
    east = math.radians(longitude2 - longitude1) * math.cos(math.radians(latitude1))
    return EARTH_RADIUS_M * math.hypot(north, east)
