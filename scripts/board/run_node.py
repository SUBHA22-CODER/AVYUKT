"""Runs on the UNO Q: takes the phone's position and runs the camera program.

Started by scripts/run_phone.py --board. secrets.json beside this file holds the keys.
Ends when the connection to the laptop closes, either program stops, or the processor
reaches 70 °C. Needs only the standard library itself; the camera program needs
edge/requirements.txt.
"""

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
STOP_AT_C = 70  # the project's own limit; the kernel slows down at 90


def too_hot(read) -> str | None:
    heat = read()
    return f"the processor reached {heat} C" if heat is not None and heat >= STOP_AT_C else None


def main() -> int:
    from avyukt_edge.workload import chip_temperature  # beside this file on the board

    secrets = json.loads((HERE / "secrets.json").read_text(encoding="utf-8"))
    environment = os.environ | secrets["environment"]
    location = HERE / "location.json"
    location.unlink(missing_ok=True)
    stop = threading.Event()

    def wait_for_laptop():
        while sys.stdin.buffer.read(1):
            pass
        stop.set()

    threading.Thread(target=wait_for_laptop, daemon=True).start()
    commands = (
        ["avyukt_edge.receive_location", "--output", str(location),
         "--host", secrets["listen"], "--port", str(secrets["phone_port"])],
        ["avyukt_edge.node", "--config", str(HERE / "node.json")])
    programs = [subprocess.Popen([sys.executable, "-m", *command], cwd=HERE, env=environment,
                                 stdin=subprocess.DEVNULL) for command in commands]
    try:
        while not stop.wait(0.5):
            if problem := too_hot(chip_temperature):
                print(f"STOPPED: {problem}", flush=True)
                return 1
            if any(p.poll() is not None for p in programs):
                print("a program on the board stopped by itself", flush=True)
                return 1
        return 0
    finally:
        for program in programs:
            if program.poll() is None:
                program.terminate()
        for program in programs:
            program.wait(timeout=10)
        location.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
