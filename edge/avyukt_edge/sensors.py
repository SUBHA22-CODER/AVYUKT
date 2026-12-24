"""Optional BMP280 temperature and pressure context.

This is never used to decide visibility or obstruction. On the UNO Q the sensor
bus belongs to the microcontroller, so the node reads values that another
program writes to a small JSON file. See docs/HARDWARE.md.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

# BMP280 datasheet operating range.
_LIMITS = {"temperature_c": (-40.0, 85.0), "pressure_hpa": (300.0, 1100.0)}


class Sensor(Protocol):
    def read(self, now: datetime | None = None) -> dict:
        """Return a reading with a status. Must never raise."""


def write_reading(path, reading: dict) -> None:
    """Replace the file in one step, so a reader never sees half of it."""
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(reading), encoding="utf-8")
    os.replace(temporary, path)


class SensorFile:
    """Reads {"sensor_id", "temperature_c", "pressure_hpa", "timestamp"}.

    An optional "simulated": true marks values that did not come from a sensor.
    """

    def __init__(self, path, max_age_s: float = 120.0):
        self._path = Path(path)
        self._max_age = max_age_s

    def read(self, now: datetime | None = None) -> dict:
        """Never raises: a sensor fault must not stop camera processing."""
        now = now or datetime.now(timezone.utc)
        reading = {
            "sensor_id": None, "temperature_c": None, "pressure_hpa": None,
            "timestamp": None, "status": "UNAVAILABLE", "simulated": False,
        }
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            taken = datetime.fromisoformat(data["timestamp"])
            values = {name: float(data[name]) for name in _LIMITS}
            age = (now - taken).total_seconds()
        except (OSError, ValueError, KeyError, TypeError):
            return reading
        reading["sensor_id"] = str(data.get("sensor_id", "BMP280"))[:64]
        reading["timestamp"] = taken.isoformat()
        reading["simulated"] = data.get("simulated") is True
        if not -5 <= age <= self._max_age:
            reading["status"] = "STALE"
        elif not all(lo <= values[n] <= hi for n, (lo, hi) in _LIMITS.items()):
            reading["status"] = "IMPLAUSIBLE"
        else:
            reading.update(values, status="OK")
        return reading
