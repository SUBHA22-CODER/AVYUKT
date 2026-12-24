"""Run AVYUKT on this computer with a phone as camera and GPS.

    python scripts/run_phone.py --rehearse    # a pretend phone, about a minute, then a report
    python scripts/run_phone.py               # a real phone; first set AVYUKT_CAMERA_URL
    python scripts/run_phone.py --board arduino@ADDRESS    # the camera program on the UNO Q

With --board, the backend stays on this computer and the board reaches it through the
SSH connection. --rehearse --split runs the board's folder on this computer.

docs/PHONE_SETUP.md has the settings for the phone. With a real phone nothing is
simulated: events are marked as real. Pictures and positions stay on this computer,
and only events are kept. Ctrl+C stops what this script started.
"""

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
from run_demo import METRE, ROOT, call, demo_database, python, wait_until_up
from run_mobile_demo import (
    CAMERA_HEIGHT,
    CAR_AHEAD_M,
    FPS,
    HFOV_DEG,
    HORIZON,
    RIDES,
    SPEED,
    record,
    rider,
)

sys.path[:0] = [str(ROOT / "edge")]
from avyukt_edge.profile import load  # noqa: E402

WORK = ROOT / "clips" / "phone"
NODE = "PHONE-01"
BOARD_SENSORS = "/home/arduino/ArduinoApps/avyukt-sensors/data/sensors.json"
# The board's own Python has no OpenCV. testing/vision_board/install.sh made this one.
BOARD_PYTHON = "/home/arduino/avyukt-vision/venv/bin/python"
# Measured on the UNO Q: OpenCV 225 ms a picture, ONNX Runtime 241 to 320 ms.
ON_BOARD = {"detector_runtime": "opencv", "sensor_file": BOARD_SENSORS}


class PretendPhone:
    """Sends a drawn ride as an MJPEG stream and its positions like the GPS app does."""

    def __init__(self, receiver, token):
        clip = cv2.VideoCapture(str(WORK / "BIKE-CAR.avi"))
        self._frames = []
        while (picture := clip.read())[0]:
            self._frames.append(cv2.imencode(".jpg", picture[1])[1].tobytes())
        clip.release()
        self._receiver, self._token = receiver, token
        self.riding = self.closing = False
        self.answers = []
        phone = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.end_headers()
                started = time.monotonic()
                if not phone.riding:
                    phone.riding = True
                    threading.Thread(target=phone._send_positions, daemon=True).start()
                try:
                    for index, data in enumerate(phone._frames):
                        if phone.closing:
                            return
                        time.sleep(max(0, started + index / FPS - time.monotonic()))
                        self.wfile.write(
                            b"--frame\r\nContent-Type: image/jpeg\r\n"
                            b"Content-Length: %d\r\n\r\n%s\r\n" % (len(data), data))
                except OSError:
                    pass

            def log_message(self, *_):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_port}/video"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def _send_positions(self):
        """Once a second, in whole seconds, as the app reports them."""
        latitude, longitude = RIDES["BIKE-CAR"][:2]
        started = time.monotonic()
        while not self.closing and (t := time.monotonic() - started) < len(self._frames) / FPS:
            body = {"lat": latitude + SPEED * t * METRE, "lon": longitude, "acc": 5.0,
                    "spd": SPEED, "dir": 0.01, "time": int(time.time())}
            request = urllib.request.Request(
                self._receiver, json.dumps(body).encode(),
                {"Authorization": f"Bearer {self._token}"})
            try:
                self.answers.append(urllib.request.urlopen(request, timeout=3).status)
            except urllib.error.HTTPError as error:
                self.answers.append(error.code)
            except OSError:
                self.answers.append(None)
            time.sleep(1)

    def close(self):
        self.closing = True
        self._server.shutdown()
        self._server.server_close()


def rehearse(base, admin, phone):
    behind, opposite = rider("behind", "BIKE-CAR", -400, 0), rider("opposite", "BIKE-CAR", 500, 180)
    states, locations, latency = set(), set(), None
    started = time.monotonic()
    while (now := time.monotonic() - started) < 25:
        for one in (behind, opposite):
            one.poll(base, now)
        for node in call(f"{base}/api/v1/nodes", token=admin)["nodes"]:
            states.add(node.get("camera_state"))
            locations.add(node.get("location_state"))
            latency = node.get("processing_ms_median") or latency
        time.sleep(0.4)
    events = call(f"{base}/api/v1/events", token=admin)["events"]
    cars = [e for e in events if e["event_type"] == "stationary_obstruction"]
    error = (abs(cars[0]["latitude"] - RIDES["BIKE-CAR"][0]) / METRE - CAR_AHEAD_M
             if cars else None)
    checks = {
        "every position was accepted": len(phone.answers) >= 3 and set(phone.answers) == {204},
        "stopped vehicle found through the network stream": len(cars) == 1,
        "its position is within 25 m": error is not None and abs(error) < 25,
        "rider behind warned": behind.got("stationary_obstruction"),
        "rider on the other side not warned": not opposite.got("stationary_obstruction"),
        "events are marked as simulated": bool(events) and all(e["simulated"] for e in events),
    }
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    print(f"Camera states seen: {sorted(states)}, location: {sorted(map(str, locations))}")
    if error is not None:
        print(f"Position error along the road: {error:+.1f} m")
    print(f"Processing, median: {latency} ms. Input: SIMULATED.")
    return all(checks.values())


def watch(base, admin, processes):
    """Print what the node says about itself whenever it changes. No positions."""
    last = None
    while all(p.poll() is None for p in processes):
        for node in call(f"{base}/api/v1/nodes", token=admin)["nodes"]:
            now = {k: node.get(k) for k in ("camera_state", "location_state", "visibility_class")}
            for name in ("sensor", "light_sensor"):
                now[name] = (node.get(name) or {}).get("status")
            if now != last:
                print(time.strftime("%H:%M:%S"), now, {k: node.get(k) for k in (
                    "processing_ms_median", "processing_ms_p95", "process_cpu_percent",
                    "process_memory_mb", "received_fps", "analysed_fps",
                    "skipped_frames", "result_delay_ms", "chip_temperature_c")}, flush=True)
                last = now
        time.sleep(2)
    print("a program stopped by itself")
    return False


def make_board_folder(folder, model, node, environment, listen, phone_port):
    """Everything the board needs. secrets.json is the only file with keys."""
    if folder.exists():
        shutil.rmtree(folder)  # made by an earlier run of this script
    shutil.copytree(ROOT / "edge" / "avyukt_edge", folder / "avyukt_edge",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(model, folder)
    shutil.copy(ROOT / "scripts" / "board" / "run_node.py", folder)
    (folder / "node.json").write_text(json.dumps(
        node | {"model": model.name, "location_file": "location.json", "queue_file": "queue.db"}))
    (folder / "secrets.json").write_text(json.dumps(
        {"environment": environment, "listen": listen, "phone_port": phone_port}))
    return folder


def start_on_board(args, folder):
    """Copy the folder and start it. The program there ends with this connection."""
    options = ["-i", args.key, "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
               "-o", "ConnectTimeout=10"]
    subprocess.run(["ssh", *options, args.board,
                    "mkdir -p avyukt-live && chmod 700 avyukt-live"], check=True)
    subprocess.run(["scp", "-q", "-r", *options, *map(str, folder.iterdir()),
                    f"{args.board}:avyukt-live/"], check=True)
    return subprocess.Popen(
        ["ssh", *options, "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=5",
         "-R", f"{args.port}:127.0.0.1:{args.port}", args.board,
         f"cd avyukt-live && exec {args.board_python} run_node.py"], stdin=subprocess.PIPE)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rehearse", action="store_true", help="use a pretend phone")
    parser.add_argument("--port", type=int, default=8040)
    parser.add_argument("--phone-port", type=int, default=8070, help="for the phone's positions")
    parser.add_argument("--hfov", type=float, default=65, help="camera's horizontal view, degrees")
    parser.add_argument("--height", type=float, default=1.2, help="camera above the road, metres")
    parser.add_argument("--horizon", type=float, default=0.42, help="0 top, 1 bottom of picture")
    parser.add_argument("--profile", help="motorcycle profile; replaces the three values above")
    parser.add_argument("--split", action="store_true", help="rehearse the board's folder")
    parser.add_argument("--board", help="run the camera program there, e.g. arduino@ADDRESS")
    parser.add_argument("--key", default=os.path.expanduser("~/.ssh/avyukt_uno_q"))
    parser.add_argument("--board-python", default=BOARD_PYTHON, help="Python on the board")
    parser.add_argument("--database", help="PostgreSQL server; the test data is removed at the end")
    args = parser.parse_args()
    if args.board and args.rehearse or args.split and not args.rehearse:
        parser.error("--board needs a real phone, and --split belongs to --rehearse")
    model = ROOT / "models" / "yolox_nano.onnx"
    if not model.is_file():
        raise SystemExit("yolox_nano.onnx is missing; see README.md")
    url = os.environ.get("AVYUKT_CAMERA_URL")
    if not (args.rehearse or url):
        raise SystemExit("set AVYUKT_CAMERA_URL, or use --rehearse; see docs/PHONE_SETUP.md")
    WORK.mkdir(parents=True, exist_ok=True)
    for old in WORK.glob("phone.db*"):
        old.unlink()
    with demo_database(args.database, WORK / "phone.db") as database:
        return run(args, database, model, url)


def run(args, database, model, url):
    camera = {"hfov_deg": args.hfov, "height_m": args.height, "horizon": args.horizon}
    measured = bool(args.rehearse)  # the drawing's own values are exact
    if args.profile and not args.rehearse:
        known, measured, missing = load(args.profile).camera()
        camera |= known
        print("Profile:", "; ".join(missing) or "camera measured")
    if not measured:
        print("The camera's place is not measured, so every hazard stays unconfirmed.")
    if args.rehearse:
        record("BIKE-CAR", folder=WORK)
        camera = {"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON}
    base = f"http://127.0.0.1:{args.port}"
    key, admin = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    # A real phone keeps its token, so that it is typed in only once.
    token_file = WORK / "phone-token.txt"
    if args.rehearse:
        token = secrets.token_urlsafe(24)
    else:
        if not token_file.is_file():
            token_file.write_text(secrets.token_urlsafe(18))
        token = token_file.read_text().strip()
    location = WORK / "location.json"
    for old in (location, *WORK.glob("queue.db*")):
        old.unlink(missing_ok=True)
    node = {"node_id": NODE, "mode": "mobile", "camera_id": "phone-1", "sample_fps": 5,
            "backend_url": base, "simulated": args.rehearse, "camera": camera,
            "camera_measured": measured}
    processes, phone = [], None
    try:
        processes.append(python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment",
            "--port", str(args.port), "--no-access-log", "--log-level", "warning",
            cwd="backend", AVYUKT_NODE_KEYS=f"{NODE}={key}", AVYUKT_ADMIN_TOKEN=admin,
            AVYUKT_DATABASE=database))
        wait_until_up(base, processes[0])
        if args.rehearse:
            phone = PretendPhone(f"http://127.0.0.1:{args.phone_port}/location", token)
            url = phone.url
        environment = {"AVYUKT_NODE_KEY": key, "AVYUKT_CAMERA_URL": url,
                       "AVYUKT_PHONE_TOKEN": token}
        listen = "127.0.0.1" if args.rehearse else "0.0.0.0"
        if args.board or args.split:
            if args.board:
                node |= ON_BOARD
            folder = make_board_folder(
                WORK / "board", model, node, environment, listen, args.phone_port)
            processes.append(start_on_board(args, folder) if args.board else subprocess.Popen(
                [sys.executable, "run_node.py"], cwd=folder, stdin=subprocess.PIPE))
        else:
            (WORK / "node.json").write_text(json.dumps(node | {
                "model": str(model), "location_file": str(location),
                "queue_file": str(WORK / "queue.db")}))
            processes.append(python(
                "-m", "avyukt_edge.receive_location", "--output", str(location), "--port",
                str(args.phone_port), "--host", listen, cwd="edge", AVYUKT_PHONE_TOKEN=token))
            processes.append(python("-m", "avyukt_edge.node", "--config",
                                    str(WORK / "node.json"), cwd="edge", **environment))
        if args.rehearse:
            return 0 if rehearse(base, admin, phone) else 1
        (WORK / "admin-token.txt").write_text(admin)
        print(f"Dashboard: {base}/console, token in {WORK / 'admin-token.txt'}")
        print(f"Phone positions: port {args.phone_port}, path /location, token in {token_file}")
        return 0 if watch(base, admin, processes) else 1
    except KeyboardInterrupt:
        return 0
    finally:
        if phone:
            phone.close()
        for process in reversed(processes):
            if process.stdin:  # the board's program ends by itself when this closes
                process.stdin.close()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    pass
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
        location.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
