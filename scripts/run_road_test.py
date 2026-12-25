"""Play real road footage once through the whole system and write down what happened.

    python scripts/run_road_test.py "VIDEO" --database SERVER

Nothing is judged a success here: result.json holds counts, events and what the rider
page showed, whatever they are. Everything runs on this computer. The rider is simulated.
Results and screenshots go to clips/road-test/, which Git ignores: footage shows people.
"""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import cv2
from run_dashboard import MODEL, camera_settings
from run_demo import ROOT, call, demo_database, python, wait_until_up

WORK = ROOT / "clips" / "road-test"


def checksum(path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def describe(path) -> dict:
    video = cv2.VideoCapture(str(path))
    frames, fps = int(video.get(cv2.CAP_PROP_FRAME_COUNT)), video.get(cv2.CAP_PROP_FPS)
    if not frames or not fps:
        raise SystemExit("this video cannot be read")
    return {"file": Path(path).name, "sha256": checksum(path), "bytes": os.path.getsize(path),
            "frames": frames, "fps": round(fps, 3), "seconds": round(frames / fps, 2),
            "width": int(video.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(video.get(cv2.CAP_PROP_FRAME_HEIGHT))}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("video")
    parser.add_argument("--camera", help="settings of a fixed camera; default is a moving one")
    parser.add_argument("--port", type=int, default=8030)
    parser.add_argument("--database", help="PostgreSQL server; its test data is removed")
    args = parser.parse_args()
    args.video = str(Path(args.video).resolve())  # the camera program runs in another folder
    WORK.mkdir(parents=True, exist_ok=True)
    for old in WORK.glob("*"):
        old.unlink()
    with demo_database(args.database, WORK / "test.db") as database:
        return run(args, database)


def run(args, database):
    base, video = f"http://127.0.0.1:{args.port}", describe(args.video)
    key, admin, view = secrets.token_urlsafe(24), secrets.token_urlsafe(24), WORK / "view.json"
    config = {"node_id": "ROAD-01", "camera_id": "camera-1", "sample_fps": 5,
              "backend_url": base, "model": str(MODEL)} | camera_settings(args.camera)
    (WORK / "node.json").write_text(json.dumps(config))
    processes, beats = [], []
    try:
        processes.append(python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment", "--port",
            str(args.port), "--no-access-log", "--log-level", "warning", cwd="backend",
            AVYUKT_NODE_KEYS=f"ROAD-01={key}", AVYUKT_ADMIN_TOKEN=admin,
            AVYUKT_DATABASE=database, AVYUKT_REPLAY_FILE=str(view),
            AVYUKT_REPLAY_VIDEO=args.video))
        wait_until_up(base, processes[0])
        browser = subprocess.Popen(
            ["node", str(ROOT / "tests/browser/road_test.mjs")],
            env=os.environ | {"AVYUKT_BASE": base, "AVYUKT_TEST_ADMIN": admin,
                              "AVYUKT_SCREENSHOTS": str(WORK)})
        processes.append(browser)
        while not (WORK / "page-open").is_file() and browser.poll() is None:
            time.sleep(0.2)
        node = python("-m", "avyukt_edge.node", "--config", str(WORK / "node.json"),
                      "--file", args.video, "--view", str(view), cwd="edge", AVYUKT_NODE_KEY=key)
        processes.append(node)
        limit = time.monotonic() + video["seconds"] + 150  # the last events have to run out
        while browser.poll() is None and time.monotonic() < limit:
            beats += call(f"{base}/api/v1/nodes", token=admin)["nodes"]
            time.sleep(2)
        node.wait(timeout=20)
        data = json.loads(view.read_text(encoding="utf-8"))
        data.pop("picture")
        data.pop("recent")
        page = WORK / "page.json"
        result = {
            "video": video, "unchanged": checksum(args.video) == video["sha256"],
            "database": "PostgreSQL" if args.database else "SQLite",
            "exit_codes": {"node": node.returncode, "browser": browser.poll()},
            "camera_program": data,
            "processing_ms": [{k: b[k] for k in ("processing_ms_median", "processing_ms_p95")}
                              for b in beats if b["processing_ms_median"]][-1:],
            "settings": camera_settings(args.camera),
            "events_in_backend": call(f"{base}/api/v1/events", token=admin)["events"],
            "rider_page": json.loads(page.read_text(encoding="utf-8")) if page.is_file() else None}
        (WORK / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=1))
        return node.returncode or browser.poll() or 0
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
