"""Keep the AVYUKT dashboard running on this computer.

    python scripts/run_dashboard.py --database SERVER                # this computer only
    python scripts/run_dashboard.py --database SERVER --network      # also phones on this Wi-Fi

    --replay VIDEO    also analyse a recorded road video, shown as RECORDED REPLAY. The page
                      /replay shows it with a simulated rider
    --camera FILE     the video comes from a fixed camera with these settings
    --simulation      also run the drawn motorcycle ride, shown as SIMULATION

A real phone camera is added with scripts/connect_phone.py while this runs, and is shown
as LIVE. With --network use only your own hotspot or home network: the page and its token
travel unencrypted. Never forward the port to the internet. Ctrl+C stops everything.
"""

import argparse
import json
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

from run_demo import ROOT, demo_database, python, wait_until_up

WORK = ROOT / "clips" / "dashboard"
KEYS = WORK / "keys.json"
VIEW = WORK / "replay-view.json"
MODEL = ROOT / "models" / "yolox_nano.onnx"
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # none that look alike, for typing on a phone


def load_keys() -> dict:
    """Kept between starts, in a folder that Git ignores."""
    if KEYS.is_file():
        return json.loads(KEYS.read_text())
    keys = {name: secrets.token_urlsafe(24) for name in ("PHONE-01", "REPLAY-01", "SIM-01")}
    keys["admin"] = "-".join("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(4))
    KEYS.write_text(json.dumps(keys))
    (WORK / "dashboard-token.txt").write_text(keys["admin"])
    return keys


def own_address() -> str | None:
    """This computer's address on the network that has the default route."""
    text = subprocess.run(["route", "print", "-4", "0.0.0.0"], capture_output=True, text=True,
                          errors="replace").stdout if sys.platform == "win32" else ""
    found = re.search(r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+\S+\s+(\d+\.\d+\.\d+\.\d+)", text, re.M)
    return found and found[1]


def camera_settings(file) -> dict:
    """Of the camera that made a recorded video. Without a file: on a motorcycle, unmeasured."""
    if file:
        return json.loads(Path(file).read_text(encoding="utf-8"))
    return {"mode": "mobile", "camera_measured": False, "label": "Recorded real-road footage"}


def start_node(name, keys, base, arguments, **settings):
    config = {"node_id": name, "mode": "mobile", "camera_id": "camera-1", "sample_fps": 5,
              "backend_url": base, "model": str(MODEL)} | settings
    path = WORK / f"{name}.json"
    path.write_text(json.dumps(config))
    return python("-m", "avyukt_edge.node", "--config", str(path), "--loop", *arguments,
                  cwd="edge", AVYUKT_NODE_KEY=keys[name])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--network", action="store_true", help="let phones on this Wi-Fi in")
    parser.add_argument("--database", help="PostgreSQL server; the data is removed at the end")
    parser.add_argument("--replay", help="a recorded video")
    parser.add_argument("--camera", help="settings of the fixed camera that made the video")
    parser.add_argument("--simulation", action="store_true")
    args = parser.parse_args()
    if (args.replay or args.simulation) and not MODEL.is_file():
        raise SystemExit("yolox_nano.onnx is missing; see README.md")
    WORK.mkdir(parents=True, exist_ok=True)
    VIEW.unlink(missing_ok=True)
    for old in WORK.glob("dashboard.db*"):
        old.unlink()
    with demo_database(args.database, WORK / "dashboard.db") as database:
        return run(args, database, load_keys())


def run(args, database, keys):
    base, processes = f"http://127.0.0.1:{args.port}", []
    try:
        nodes = ",".join(f"{name}={key}" for name, key in keys.items() if name != "admin")
        processes.append(python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment",
            "--host", "0.0.0.0" if args.network else "127.0.0.1", "--port", str(args.port),
            "--no-access-log", "--log-level", "warning", cwd="backend",
            AVYUKT_NODE_KEYS=nodes, AVYUKT_ADMIN_TOKEN=keys["admin"], AVYUKT_DATABASE=database,
            AVYUKT_REPLAY_FILE=str(VIEW) if args.replay else "",
            AVYUKT_REPLAY_VIDEO=str(Path(args.replay).resolve()) if args.replay else ""))
        wait_until_up(base, processes[0])
        if args.replay:
            video = str(Path(args.replay).resolve())  # the camera program has another folder
            processes.append(start_node(
                "REPLAY-01", keys, base, ["--file", video, "--view", str(VIEW)],
                **camera_settings(args.camera)))
        if args.simulation:
            from run_mobile_demo import CAMERA_HEIGHT, HFOV_DEG, HORIZON, record
            record("BIKE-CAR", folder=WORK)
            processes.append(start_node(
                "SIM-01", keys, base, ["--file", str(WORK / "BIKE-CAR.avi"), "--location",
                                       str(WORK / "BIKE-CAR-location.json")],
                simulated=True, label="Drawn motorcycle ride",
                camera={"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON}))
        print(f"On this computer: {base}/console")
        if args.replay:
            print(f"Road video:       {base}/replay")
        if args.network:
            print(f"On the phone:     http://{own_address()}:{args.port}/console")
        print(f"Token:            in {WORK / 'dashboard-token.txt'}")
        print("Ctrl+C stops everything.", flush=True)
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
        print("a program stopped unexpectedly", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
