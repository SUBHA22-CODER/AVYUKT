"""Do the real sensors' readings arrive in AVYUKT's backend?

    .venv\\Scripts\\python testing/system_tests/check_sensors_reach_backend.py arduino@BOARD

REAL: the readings, the node program, HTTP and the backend. SIMULATED: the video and the
position. The laptop fetches the sensor file from the board, because the camera program
does not run on the board yet. Takes about 40 seconds.
"""

import json
import secrets
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts")]
from run_demo import WORK, call, prepare, python, wait_until_up  # noqa: E402

PORT = 8016
BASE = f"http://127.0.0.1:{PORT}"
SOURCE = "ArduinoApps/avyukt-sensors/data/sensors.json"


def fetch(board):
    text = subprocess.run(
        ["ssh", "-i", str(Path.home() / ".ssh/avyukt_uno_q"), "-o", "BatchMode=yes",
         "-o", "ConnectTimeout=10", board, f"cat {SOURCE}"],
        capture_output=True, text=True, check=True).stdout
    (WORK / "sensors.json").write_text(text, encoding="utf-8")
    return json.loads(text)


def main(board):
    print(datetime.now().astimezone().isoformat(timespec="seconds"))
    config = prepare(BASE) | {"sensor_file": str(WORK / "sensors.json")}
    (WORK / "node.json").write_text(json.dumps(config, indent=2))
    key, admin = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    processes, sent, seen = [], [], []
    fetch(board)
    try:
        processes.append(python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment", "--port",
            str(PORT), "--no-access-log", "--log-level", "warning", cwd="backend",
            AVYUKT_NODE_KEYS=f"{config['node_id']}={key}", AVYUKT_ADMIN_TOKEN=admin,
            AVYUKT_DATABASE=str(WORK / "demo.db")))
        wait_until_up(BASE, processes[0])
        processes.append(python(
            "-m", "avyukt_edge.node", "--config", str(WORK / "node.json"), "--file",
            str(ROOT / "clips/demo.avi"), "--loop", cwd="edge", AVYUKT_NODE_KEY=key))
        for _ in range(8):
            row = fetch(board)
            sent.append((row["temperature_c"], row["pressure_hpa"], row["light"]["illuminance_lx"]))
            time.sleep(3)
            for node in call(f"{BASE}/api/v1/nodes", token=admin)["nodes"]:
                sensor, light = node.get("sensor") or {}, node.get("light_sensor") or {}
                print(datetime.now().strftime("%H:%M:%S"), "board", sent[-1], "| backend",
                      sensor, light, flush=True)
                seen.append((sensor.get("temperature_c"), sensor.get("pressure_hpa"),
                             light.get("illuminance_lx")))
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            process.wait(timeout=10)
    matches = sum(value in sent for value in seen)
    print(f"{matches} of {len(seen)} backend values are readings of the real sensors")
    return 0 if matches >= 3 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
