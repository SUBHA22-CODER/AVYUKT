"""Pretend BMP280 for development. The values are invented and marked simulated.

    python -m avyukt_edge.mock_bmp280 --output ../clips/bmp280.json

It writes the same file the real sensor program will write, so the node cannot
tell the difference except for the "simulated" mark.
"""

import argparse
import math
import sys
import time
from datetime import datetime, timedelta, timezone

from .sensors import write_reading


def mock_reading(now: datetime, fault: str | None = None) -> dict:
    """A smooth daily cycle. fault is None, "stale" or "implausible"."""
    day = (now.hour * 60 + now.minute) / 1440
    reading = {
        "sensor_id": "MOCK-BMP280", "simulated": True, "timestamp": now.isoformat(),
        "temperature_c": round(26 - 5 * math.cos(2 * math.pi * (day - 0.1)), 2),
        "pressure_hpa": round(1008 + 1.5 * math.cos(4 * math.pi * day), 2),
    }
    if fault == "stale":
        reading["timestamp"] = (now - timedelta(hours=1)).isoformat()
    elif fault == "implausible":
        reading["pressure_hpa"] = 0.0
    return reading


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", required=True, help="the node's sensor_file")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--count", type=int, help="stop after this many readings")
    parser.add_argument("--fault", choices=("stale", "implausible"))
    args = parser.parse_args(argv)
    written = 0
    try:
        while args.count is None or written < args.count:
            write_reading(args.output, mock_reading(datetime.now(timezone.utc), args.fault))
            written += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
