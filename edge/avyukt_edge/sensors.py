"""Optional BMP280 temperature and pressure, and BH1750 light level, for context.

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
# BH1750: 16 bits at 1.2 counts per lux.
_LIGHT_LIMITS = {"illuminance_lx": (0.0, 54612.5)}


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
    An optional "light" holds a BH1750 reading: {"sensor_id", "illuminance_lx", "timestamp"}.
    """

    def __init__(self, path, max_age_s: float = 120.0):
        self._path = Path(path)
        self._max_age = max_age_s

    def read(self, now: datetime | None = None) -> dict:
        """Never raises: a sensor fault must not stop camera processing."""
        return self._check(self._load(), _LIMITS, "BMP280", now)

    def read_light(self, now: datetime | None = None) -> dict | None:
        """None when no light sensor was ever found. Never raises."""
        data = self._load()
        if not isinstance(data, dict) or "light" not in data:
            return None
        return self._check(data["light"], _LIGHT_LIMITS, "BH1750", now)

    def _load(self):
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _check(self, data, limits, name, now) -> dict:
        now = now or datetime.now(timezone.utc)
        reading = {
            "sensor_id": None, **dict.fromkeys(limits),
            "timestamp": None, "status": "UNAVAILABLE", "simulated": False,
        }
        try:
            taken = datetime.fromisoformat(data["timestamp"])
            values = {field: float(data[field]) for field in limits}
            age = (now - taken).total_seconds()
        except (ValueError, KeyError, TypeError):
            return reading
        reading["sensor_id"] = str(data.get("sensor_id", name))[:64]
        reading["timestamp"] = taken.isoformat()
        reading["simulated"] = data.get("simulated") is True
        if not -5 <= age <= self._max_age:
            reading["status"] = "STALE"
        elif not all(lo <= values[n] <= hi for n, (lo, hi) in limits.items()):
            reading["status"] = "IMPLAUSIBLE"
        else:
            reading.update(values, status="OK")
        return reading
