"""Watch the sensor file for a while and say whether real, fresh values arrive.

    python -m avyukt_edge.check_sensors --file ~/ArduinoApps/avyukt-sensors/data/sensors.json

Prints every new reading, then one line of JSON. Exit code 0 only if both sensors gave
at least five fresh and plausible readings. This cannot tell whether a value is exact:
compare it with a thermometer. Needs only the standard library.
"""

import argparse
import json
import sys
import time
from collections import Counter

from .sensors import SensorFile

FIELDS = {"bmp280": ("temperature_c", "pressure_hpa"), "bh1750": ("illuminance_lx",)}
MIN_SAMPLES = 5


def summarise(readings, fields, missing) -> dict:
    """readings: one per distinct time of measurement."""
    states = Counter(r["status"] for r in readings)
    good = [r for r in readings if r["status"] == "OK"]
    result = {"samples": len(readings), "states": dict(states)}
    if not readings:
        return result | {"result": missing}
    for field in fields if good else ():
        values = [r[field] for r in good]
        result[field] = {"min": min(values), "max": max(values),
                         "mean": round(sum(values) / len(values), 2)}
    result |= {"sensor_id": readings[-1]["sensor_id"], "first": readings[0]["timestamp"],
               "last": readings[-1]["timestamp"]}
    if any(r["simulated"] for r in readings):
        verdict = "SIMULATED"
    elif len(good) < len(readings):
        verdict = "FAULTS"
    else:
        verdict = "OK" if len(good) >= MIN_SAMPLES else "TOO_FEW_SAMPLES"
    return result | {"result": verdict}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", required=True)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--every", type=float, default=1.0, help="seconds between looks")
    args = parser.parse_args(argv)
    source = SensorFile(args.file, max_age_s=20)
    seen = {name: {} for name in FIELDS}
    unavailable = Counter()
    end = time.monotonic() + args.seconds
    while time.monotonic() < end:
        for name, reading in ("bmp280", source.read()), ("bh1750", source.read_light()):
            if reading is None or reading["timestamp"] is None:
                unavailable[name] += reading is not None
            elif reading["timestamp"] not in seen[name]:
                seen[name][reading["timestamp"]] = reading
                values = " ".join(f"{f}={reading[f]}" for f in FIELDS[name])
                print(reading["timestamp"], name, reading["status"], values, flush=True)
        time.sleep(args.every)
    result = {name: summarise(list(seen[name].values()), FIELDS[name],
                              "NOT_FOUND" if name == "bh1750" else "NO_READING")
              | {"looks_without_reading": unavailable[name]} for name in FIELDS}
    print(json.dumps(result))
    return 0 if all(r["result"] == "OK" for r in result.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
