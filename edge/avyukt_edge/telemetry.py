"""Recorded values of a phone's sensors, matched to the frames of a video.

One JSON object per line. "t" is in seconds on one clock of the phone:

    {"kind": "gps", "t": 12.0, "latitude", "longitude", "accuracy_m", "speed_mps", "heading_deg"}
    {"kind": "accel", "t": 12.01, "x", "y", "z"}         m/s2, gravity included
    {"kind": "gyro", "t": 12.01, "x", "y", "z"}          rad/s
    {"kind": "orientation", "t": 12.01, "roll_deg", "pitch_deg"}   0 with the bike upright

A CSV file of the Android app GPSLogger works too. Its times are UTC, so "t" is then in
seconds since 1970. A speed or heading that the phone did not know stays unknown.

A frame gets the newest value from before it, never a later one, and nothing if that is
too old. So a replay knows no more than a live ride would.

Only gps and roll are used for decisions. In a steady curve an accelerometer shows no
lean, because gravity and the sideways force add up along the bike's own axis. It only
serves to measure vibration.
"""

import bisect
import csv
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from .location import RecordedLocation, _number, parse_fix

LIMITS = {
    "accel": {"x": 160, "y": 160, "z": 160}, "gyro": {"x": 40, "y": 40, "z": 40},
    "orientation": {"roll_deg": 180},
}
MAX_AGE_S = {"gps": 1.5, "accel": 0.2, "gyro": 0.2, "orientation": 0.2}


def _valid(row) -> bool:
    if not isinstance(row, dict) or _number(row.get("t"), -1e12, 1e12) is None:
        return False
    if row.get("kind") == "gps":
        return parse_fix(row) is not None
    limits = LIMITS.get(row.get("kind"))
    return limits is not None and all(
        _number(row.get(name), -limit, limit) is not None for name, limit in limits.items())


def _gpslogger(lines):
    comma = max(",;\t", key=lines[0].count)
    for row in csv.DictReader(lines, delimiter=comma):
        def number(name, row=row):
            try:
                return float((row.get(name) or "").replace(",", "."))
            except ValueError:
                return None

        try:
            t = datetime.fromisoformat(row["time"])
            t = t.timestamp() if t.tzinfo else None
        except (KeyError, TypeError, ValueError):
            t = None
        yield {"kind": "gps", "t": t, "latitude": number("lat"), "longitude": number("lon"),
               "accuracy_m": number("accuracy"), "speed_mps": number("speed"),
               "heading_deg": number("bearing")}


def _json_lines(lines):
    for line in lines:
        try:
            yield json.loads(line)
        except ValueError:
            yield None


class Telemetry:
    """A LocationSource that also knows how far the bike leans."""

    def __init__(self, path, video_starts_at=0.0):
        """video_starts_at: "t" at the first frame, see docs/CAMERA_CALIBRATION.md."""
        self._rows, self._rejected = {kind: [] for kind in MAX_AGE_S}, 0
        text = Path(path).read_text(encoding="utf-8-sig")
        lines = [line for line in text.splitlines() if line.strip()]
        table = bool(lines) and lines[0].lower().startswith("time")
        for row in _gpslogger(lines) if table else _json_lines(lines):
            if _valid(row):
                self._rows[row["kind"]].append(row | {"t": row["t"] - video_starts_at})
            else:
                self._rejected += 1
        for rows in self._rows.values():
            rows.sort(key=lambda r: r["t"])
        self._times = {kind: [r["t"] for r in rows] for kind, rows in self._rows.items()}
        self._gps = RecordedLocation(self._rows["gps"], MAX_AGE_S["gps"], start=0.0)

    @property
    def problem(self):
        return self._gps.problem

    def read(self, now, clock):
        return self._gps.read(now, clock)

    def restart(self):
        pass  # the times belong to the video, not to a connection

    def latest(self, kind, clock) -> dict | None:
        index = bisect.bisect_right(self._times[kind], clock) - 1
        if index < 0 or clock - self._times[kind][index] > MAX_AGE_S[kind]:
            return None
        return self._rows[kind][index]

    def lean_deg(self, clock) -> float | None:
        row = self.latest("orientation", clock)
        return row and row["roll_deg"]

    def summary(self) -> dict:
        """What was recorded, without any position."""
        strength = np.array([np.hypot(np.hypot(r["x"], r["y"]), r["z"])
                             for r in self._rows["accel"]])
        return {
            "counts": {kind: len(rows) for kind, rows in self._rows.items() if rows},
            "rejected": self._rejected,
            "speed_rows": sum(r.get("speed_mps") is not None for r in self._rows["gps"]),
            # Includes braking and accelerating, which are slow and small next to it.
            "vibration_rms_mps2": round(float(strength.std()), 2) if len(strength) >= 50 else None,
        }
