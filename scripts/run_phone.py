"""Run AVYUKT on this computer with a phone as camera and GPS.

    python scripts/run_phone.py --rehearse    # a pretend phone, about a minute, then a report
    python scripts/run_phone.py               # a real phone; first set AVYUKT_CAMERA_URL

docs/PHONE_SETUP.md has the settings for the phone. With a real phone nothing is
simulated: events are marked as real. Pictures and positions stay on this computer,
and only events are kept. Ctrl+C stops what this script started.
"""

import argparse
import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
from run_demo import METRE, ROOT, call, python, wait_until_up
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

WORK = ROOT / "clips" / "phone"
NODE = "PHONE-01"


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
            if now != last:
                print(time.strftime("%H:%M:%S"), now, "ms:", node.get("processing_ms_median"),
                      flush=True)
                last = now
        time.sleep(2)
    print("a program stopped by itself")
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rehearse", action="store_true", help="use a pretend phone")
    parser.add_argument("--port", type=int, default=8040)
    parser.add_argument("--phone-port", type=int, default=8070, help="for the phone's positions")
    parser.add_argument("--hfov", type=float, default=65, help="camera's horizontal view, degrees")
    parser.add_argument("--height", type=float, default=1.2, help="camera above the road, metres")
    parser.add_argument("--horizon", type=float, default=0.42, help="0 top, 1 bottom of picture")
    args = parser.parse_args()
    model = ROOT / "models" / "yolox_nano.onnx"
    if not model.is_file():
        raise SystemExit("yolox_nano.onnx is missing; see README.md")
    url = os.environ.get("AVYUKT_CAMERA_URL")
    if not (args.rehearse or url):
        raise SystemExit("set AVYUKT_CAMERA_URL, or use --rehearse; see docs/PHONE_SETUP.md")
    WORK.mkdir(parents=True, exist_ok=True)
    camera = {"hfov_deg": args.hfov, "height_m": args.height, "horizon": args.horizon}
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
    location, database = WORK / "location.json", WORK / "phone.db"
    for old in (location, *WORK.glob("phone.db*"), *WORK.glob("queue.db*")):
        old.unlink(missing_ok=True)
    (WORK / "node.json").write_text(json.dumps({
        "node_id": NODE, "mode": "mobile", "camera_id": "phone-1", "sample_fps": 5,
        "backend_url": base, "model": str(model), "simulated": args.rehearse, "camera": camera,
        "location_file": str(location), "queue_file": str(WORK / "queue.db")}))
    processes, phone = [], None
    try:
        processes.append(python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment",
            "--port", str(args.port), "--no-access-log", "--log-level", "warning",
            cwd="backend", AVYUKT_NODE_KEYS=f"{NODE}={key}", AVYUKT_ADMIN_TOKEN=admin,
            AVYUKT_DATABASE=str(database)))
        wait_until_up(base, processes[0])
        processes.append(python(
            "-m", "avyukt_edge.receive_location", "--output", str(location),
            "--port", str(args.phone_port), "--host",
            "127.0.0.1" if args.rehearse else "0.0.0.0", cwd="edge", AVYUKT_PHONE_TOKEN=token))
        if args.rehearse:
            time.sleep(2)
            phone = PretendPhone(f"http://127.0.0.1:{args.phone_port}/location", token)
            url = phone.url
        processes.append(python("-m", "avyukt_edge.node", "--config", str(WORK / "node.json"),
                                cwd="edge", AVYUKT_NODE_KEY=key, AVYUKT_CAMERA_URL=url))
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
        for process in processes:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
        location.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
