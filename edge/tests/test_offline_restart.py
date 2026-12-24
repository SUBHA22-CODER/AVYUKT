"""A real node program is killed while offline and started again. Uses a drawn clip."""

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import cv2
import pytest

from road_sim import CAMERA_HEIGHT, HFOV_DEG, HORIZON, H, Road, W

EDGE = Path(__file__).resolve().parents[1]


@pytest.fixture
def backend():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append((self.path, body))
            self.send_response(201)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    yield server, received
    server.server_close()


def waiting(path):
    from avyukt_edge.queue import EventQueue
    if not path.exists():
        return 0
    queue = EventQueue(path)
    try:
        return len(queue)
    finally:
        queue.close()


def test_event_found_offline_is_delivered_once_after_a_kill_and_restart(tmp_path, backend):
    server, received = backend  # listening, but not answering yet
    road = Road(14, fog=0.06)
    clip = cv2.VideoWriter(str(tmp_path / "fog.avi"), cv2.VideoWriter_fourcc(*"MJPG"), 10, (W, H))
    for index in range(110):
        clip.write(road.frame(index / 10))
    clip.release()
    unused = "http://127.0.0.1:9"  # nothing listens here
    settings = {"node_id": "BIKE", "mode": "mobile", "sample_fps": 2, "queue_file": "q.db",
                "camera": {"hfov_deg": HFOV_DEG, "height_m": CAMERA_HEIGHT, "horizon": HORIZON}}

    def start(url):
        (tmp_path / "node.json").write_text(json.dumps(settings | {"backend_url": url}))
        return subprocess.Popen(
            [sys.executable, "-m", "avyukt_edge.node", "--config", str(tmp_path / "node.json"),
             "--file", str(tmp_path / "fog.avi")], cwd=EDGE,
            env=os.environ | {"AVYUKT_NODE_KEY": "k" * 20})

    node = start(unused)
    deadline = time.monotonic() + 30
    while waiting(tmp_path / "q.db") == 0 and node.poll() is None:
        assert time.monotonic() < deadline
        time.sleep(0.3)
    node.kill()
    node.wait()
    queued = waiting(tmp_path / "q.db")
    assert queued >= 1 and received == []

    threading.Thread(target=server.serve_forever, daemon=True).start()
    node = start(f"http://127.0.0.1:{server.server_port}")
    while sum(path.endswith("/events") for path, _ in received) < queued:
        assert time.monotonic() < deadline + 30
        time.sleep(0.1)
    node.kill()
    node.wait()
    server.shutdown()
    events = [body for path, body in received if path.endswith("/events")]
    assert len({e["event_id"] for e in events}) == len(events)
    assert events[0]["event_type"] in ("visibility_degradation", "node_health")
