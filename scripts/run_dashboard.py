"""Keep the AVYUKT dashboard running on this computer.

    python scripts/run_dashboard.py --database SERVER                # this computer only
    python scripts/run_dashboard.py --database SERVER --network      # also phones on this Wi-Fi

    --replay VIDEO    also analyse a recorded road video, shown as RECORDED REPLAY. The page
                      /replay shows it with a simulated rider
    --camera FILE     the video comes from a fixed camera with these settings
    --simulation      also run the drawn motorcycle ride, shown as SIMULATION

The page /admin starts ready demonstrations and takes an uploaded video, also without
--replay. The upload stays in clips/dashboard/uploads until the next upload or start.

The page /admin/live connects a phone camera (scripts/connect_phone.py does it without the
page, and with the phone's position). It is shown as LIVE. With --network use only your own
hotspot or home network: the page and its token travel unencrypted. Never forward the port to
the internet. Ctrl+C stops everything.
"""

import argparse
import json
import re
import secrets
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

from board_sensors import BoardSensors
from run_demo import ROOT, call, demo_database, python, refuse_used_port, wait_until_up

WORK = ROOT / "clips" / "dashboard"
KEYS = WORK / "keys.json"
VIEW = WORK / "replay-view.json"
UPLOADS = WORK / "uploads"
LIVE_VIEW = WORK / "live-view.json"  # the phone's latest picture, while it is connected
PORT = WORK / "port.txt"
BOARD = WORK / "board.json"  # the UNO Q with the sensors; written by --board
FOOTAGE = ROOT / "clips" / "public-footage"  # downloaded, see docs/DEMO_GUIDE.md
SETTINGS = ROOT / "testing" / "footage_tests"
OWN_RIDES = ROOT / "video clips"  # the first video in it; not in Git
REAL_DEMOS = {"car": ("manhole/manhole.webm", "fixed-camera-stopped-car.json"),
              "traffic": ("cobble/cobble.webm", "fixed-camera-passing-cars.json")}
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


def upload_settings(wish) -> dict:
    """An uploaded video has no position and no speed, and none is claimed."""
    if wish["camera"] == "motorcycle":
        return camera_settings(None) | {"label": "Uploaded video, motorcycle camera"}
    top = wish["road_top"] / 100
    return {"mode": "roadside", "simulated": True, "latitude": 22.5726, "longitude": 88.3639,
            "road_direction_deg": 180, "label": "Uploaded video, fixed camera (made-up position)",
            "lane_polygon": [[0, top], [1, top], [1, 1], [0, 1]]}


def own_ride() -> Path | None:
    return next(iter(sorted(OWN_RIDES.glob("*.mp4"))), None)


def demos() -> list:
    return ["ride", *(name for name, (video, _) in REAL_DEMOS.items()
                      if (FOOTAGE / video).is_file()), *(["night"] if own_ride() else [])]


def draw_ride():
    """A drawn motorcycle ride past a stopped car, with made-up positions. Kept."""
    video, places = WORK / "drawn-ride.webm", WORK / "drawn-ride.json"
    if not (video.is_file() and places.is_file()):
        import cv2
        from run_mobile_demo import Thing, record
        # 15 s, so that one can follow it. The car is reached after 12 s.
        record("RIDE", (22.5726, 88.3639, 15, {"things": [Thing(168, 0, 0, 3.4, 1.5)],
                                               "blur": 7}), folder=WORK)
        clip, out = cv2.VideoCapture(str(WORK / "RIDE.avi")), None
        while (picture := clip.read()[1]) is not None:
            if out is None:
                size = picture.shape[1::-1]
                out = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"VP80"), 10, size)
            out.write(picture)
        out.release()
        (WORK / "RIDE-location.json").replace(places)
    return video, places


def demo(name) -> tuple:
    """Video, settings of its camera and further arguments of the camera program."""
    if name == "ride":
        video, places = draw_ride()
        from run_mobile_demo import CAMERA_HEIGHT, HFOV_DEG, HORIZON
        return video, {"mode": "mobile", "simulated": True, "label": "Drawn motorcycle ride",
                       "camera": {"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT,
                                  "horizon": HORIZON}}, ["--location", str(places)]
    if name == "night":
        return own_ride(), camera_settings(None) | {"label": "Real motorcycle ride"}, []
    video, settings = REAL_DEMOS[name]
    return FOOTAGE / video, camera_settings(SETTINGS / settings), []


def readable(video) -> bool:
    """In its own program, because the file is not ours and may crash the reader."""
    test = "import cv2, sys; sys.exit(not cv2.VideoCapture(sys.argv[1]).read()[0])"
    try:
        return subprocess.run([sys.executable, "-c", test, str(video)], timeout=30,
                              capture_output=True).returncode == 0
    except subprocess.TimeoutExpired:
        return False


class Uploads:
    """The folder through which the backend hands over videos from the admin page."""

    def __init__(self, folder):
        self.folder, self._seen = Path(folder), None

    def _write(self, name, **content):
        spare = self.folder / f"{name}.new"
        spare.write_text(json.dumps(content))
        for _ in range(50):
            try:
                return spare.replace(self.folder / f"{name}.json")
            except PermissionError:  # Windows: it is just being read
                time.sleep(0.02)
        print(f"could not write {name}", file=sys.stderr)

    def take(self) -> dict | None:
        """A new video that can be played, once."""
        try:
            wish = json.loads((self.folder / "request.json").read_text())
        except (OSError, ValueError):
            return None
        if wish["id"] == self._seen:
            return None
        self._seen = wish["id"]
        self._write("status", id=wish["id"], state="CHECKING")
        if "demo" in wish or readable(self.folder / wish["file"]):
            return wish
        self.failed(wish, "UNREADABLE")
        (self.folder / wish["file"]).unlink(missing_ok=True)
        return None

    def started(self, wish):
        self._write("current", file=wish["file"])
        self._write("status", id=wish["id"], state="RUNNING")
        for old in self.folder.iterdir():
            if old.suffix not in (".json", ".new", ".part") and old.name != wish["file"]:
                try:
                    old.unlink()
                except PermissionError:
                    pass  # a page is still loading it; the next upload removes it

    def failed(self, wish, reason):
        self._write("status", id=wish["id"], state="FAILED", reason=reason)


def close_hazards(base, admin):
    """Those of the video before, so that they do not warn anybody about the new one."""
    for event in call(f"{base}/api/v1/events?status=active", token=admin)["events"]:
        if event["node_id"] == "REPLAY-01":
            urllib.request.urlopen(urllib.request.Request(
                f"{base}/api/v1/events/{event['event_id']}/status", b'{"state": "CLEARED"}',
                {"Content-Type": "application/json", "Authorization": f"Bearer {admin}"},
                method="PATCH"), timeout=5).close()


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
    parser.add_argument("--board", metavar="arduino@ADDRESS",
                        help="show the UNO Q's sensors; remembered for the next start")
    parser.add_argument("--open", action="store_true", help="open the admin page")
    parser.add_argument("--simulation", action="store_true")
    args = parser.parse_args()
    refuse_used_port(args.port)
    if (args.replay or args.simulation) and not MODEL.is_file():
        raise SystemExit("yolox_nano.onnx is missing; see README.md")
    WORK.mkdir(parents=True, exist_ok=True)
    VIEW.unlink(missing_ok=True)
    LIVE_VIEW.unlink(missing_ok=True)
    PORT.write_text(str(args.port))
    if args.board:
        BOARD.write_text(json.dumps({"board": args.board,
                                     "host_key": args.board.rpartition("@")[2]}))
    UPLOADS.mkdir(exist_ok=True)
    for old in [*WORK.glob("dashboard.db*"), *UPLOADS.iterdir()]:
        old.unlink()
    if MODEL.is_file():
        print("Preparing the simulated ride. Only the first time: about a minute.", flush=True)
        draw_ride()
    with demo_database(args.database, WORK / "dashboard.db") as database:
        return run(args, database, load_keys())


def run(args, database, keys):
    from phone_control import PhoneControl
    base, processes = f"http://127.0.0.1:{args.port}", []
    phone = PhoneControl(base, keys)
    sensors = BoardSensors(json.loads(BOARD.read_text()), WORK, own_address) if (
        BOARD.is_file()) else None
    uploads, replay, wish = Uploads(UPLOADS), None, None

    def start_replay(video, settings, more=()):
        # The camera program has another working folder, so it needs the full path.
        return start_node("REPLAY-01", keys, base, [
            "--file", str(Path(video).resolve()), "--view", str(VIEW), *more], **settings)

    try:
        if sensors:
            sensors.start()
        nodes = ",".join(f"{name}={key}" for name, key in keys.items() if name != "admin")
        processes.append(python(
            "-m", "uvicorn", "--factory", "avyukt_backend.app:from_environment",
            "--host", "0.0.0.0" if args.network else "127.0.0.1", "--port", str(args.port),
            "--no-access-log", "--log-level", "warning", cwd="backend",
            AVYUKT_NODE_KEYS=nodes, AVYUKT_ADMIN_TOKEN=keys["admin"], AVYUKT_DATABASE=database,
            AVYUKT_REPLAY_FILE=str(VIEW), AVYUKT_LIVE_FILE=str(LIVE_VIEW),
            AVYUKT_REPLAY_UPLOADS=str(UPLOADS) if MODEL.is_file() else "",
            AVYUKT_ENVIRONMENT_FILE=str(sensors.output) if sensors else "",
            AVYUKT_CAMERA_CONTROL=phone.listen() if MODEL.is_file() else "",
            AVYUKT_REPLAY_VIDEO=str(Path(args.replay).resolve()) if args.replay else ""))
        wait_until_up(base, processes[0])
        (UPLOADS / "demos.json").write_text(json.dumps({"demos": demos()}))
        if args.replay:
            replay = start_replay(args.replay, camera_settings(args.camera))
        if args.simulation:
            from run_mobile_demo import CAMERA_HEIGHT, HFOV_DEG, HORIZON, record
            record("BIKE-CAR", folder=WORK)
            processes.append(start_node(
                "SIM-01", keys, base, ["--file", str(WORK / "BIKE-CAR.avi"), "--location",
                                       str(WORK / "BIKE-CAR-location.json")],
                simulated=True, label="Drawn motorcycle ride",
                camera={"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON}))
        print(f"On this computer: {base}/console")
        print(f"Upload a video:   {base}/admin")
        print(f"Live camera:      {base}/admin/live")
        if args.replay:
            print(f"Road video:       {base}/replay")
        if args.network:
            print(f"On the phone:     http://{own_address()}:{args.port}/console")
        print(f"Token:            in {WORK / 'dashboard-token.txt'}")
        print("Ctrl+C stops everything.", flush=True)
        if args.open:
            webbrowser.open(f"{base}/admin")
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
            if replay and replay.poll() is not None:
                print("the video could not be analysed further", file=sys.stderr)
                replay = None
                if wish:
                    uploads.failed(wish, "STOPPED")
            new = uploads.take()
            if new:
                if replay:
                    replay.terminate()
                    replay.wait(timeout=10)
                wish, more = new, []
                if "demo" in wish:
                    video, settings, more = demo(wish["demo"])
                    wish["file"] = str(video)
                else:
                    video, settings = UPLOADS / wish["file"], upload_settings(wish)
                try:
                    VIEW.unlink(missing_ok=True)  # the pages wait for the new video
                    close_hazards(base, keys["admin"])
                except OSError as error:  # they run out by themselves after a minute
                    print("old hazards stay:", type(error).__name__, file=sys.stderr)
                uploads.started(wish)
                replay = start_replay(video, settings, more)
        print("a program stopped unexpectedly", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        phone.disconnect()
        if sensors:
            sensors.stop()
        processes += [replay] if replay else []
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
