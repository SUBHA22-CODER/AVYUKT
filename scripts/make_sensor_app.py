"""Put the sensor app for the UNO Q together in one folder. Copies files only.

    python scripts/make_sensor_app.py --output ../avyukt-sensors

It does not contact the board. docs/MCU_INTEGRATION.md has the steps after this,
including the one that replaces the microcontroller's sketch and needs approval.
"""

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ("__init__.py", "sensors.py", "mcu_sensors.py")


def make(output: Path) -> None:
    shutil.copytree(ROOT / "mcu" / "avyukt-sensors", output,  # refuses an existing folder
                    ignore=shutil.ignore_patterns("__pycache__", ".cache", "data"))
    package = output / "python" / "avyukt_edge"
    package.mkdir()
    for name in SHARED:
        shutil.copy(ROOT / "edge" / "avyukt_edge" / name, package / name)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True, help="a folder that does not exist")
    output = parser.parse_args(argv).output
    try:
        make(output)
    except FileExistsError:
        print(f"{output} already exists; nothing was changed", file=sys.stderr)
        return 1
    print(f"Made {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
