"""Connects the phone camera when the page /admin/live asks for it.

The backend passes the login on through a connection inside this computer that only it has
the secret for. The password is kept in memory only: it is in no file, no program argument
and no answer. The camera program gets it the same way as from connect_phone.py.
"""

import ipaddress
import json
import secrets
import sys
import threading
import time
from multiprocessing import AuthenticationError
from multiprocessing.connection import Listener

from connect_phone import address_of, problem_with, stream_url
from run_dashboard import LIVE_VIEW, MODEL, WORK, upload_settings
from run_demo import python

BAD_ADDRESS = "Please type the address as IP Webcam shows it, like 192.168.43.1:8080."
LABELS = {"fixed": "Live phone camera, standing still (made-up position)",
          "motorcycle": "Live phone camera, moving (no position or speed)"}


def delete(file):
    """Windows refuses while the backend is just reading it."""
    for _ in range(100):
        try:
            return file.unlink(missing_ok=True)
        except PermissionError:
            time.sleep(0.02)
    print("the last picture could not be deleted", file=sys.stderr)


class PhoneControl:
    def __init__(self, base, keys, start=python):
        self._base, self._key, self._start = base, keys["PHONE-01"], start
        self._program, self._lock = None, threading.RLock()

    def connect(self, wish) -> dict:
        try:
            host, port = address_of(wish["address"])
            if not ipaddress.ip_address(host).is_private:
                raise ValueError
        except ValueError:
            return {"problem": BAD_ADDRESS}
        login = host, port, wish["user"], wish["password"]
        if problem := problem_with(*login):
            return {"problem": problem}
        with self._lock:
            self.disconnect()
            settings = WORK / "PHONE-01.json"
            settings.write_text(json.dumps(
                {"node_id": "PHONE-01", "camera_id": "phone-1", "sample_fps": 5,
                 "backend_url": self._base, "model": str(MODEL)}
                | upload_settings(wish) | {"label": LABELS[wish["camera"]]}))
            self._program = self._start(
                "-m", "avyukt_edge.node", "--config", str(settings), "--live-view",
                str(LIVE_VIEW), cwd="edge", AVYUKT_NODE_KEY=self._key,
                AVYUKT_CAMERA_URL=stream_url(*login))
        return {"connected": True}

    def disconnect(self) -> dict:
        with self._lock:
            if self._program:
                if self._program.poll() is None:
                    self._program.terminate()
                self._program.wait(timeout=10)
                self._program = None
                for file in (LIVE_VIEW, LIVE_VIEW.with_suffix(".new")):
                    delete(file)
        return {"connected": False}

    def state(self) -> dict:
        """Also removes the last picture if the camera program ended by itself."""
        with self._lock:
            if self._program and self._program.poll() is None:
                return {"connected": True}
            return self.disconnect()

    def listen(self) -> str:
        """Answer the backend from now on. Returns the port and the secret for it."""
        secret = secrets.token_urlsafe(24)
        listener = Listener(("127.0.0.1", 0), authkey=secret.encode())
        threading.Thread(target=self._serve, args=(listener,), daemon=True).start()
        return f"{listener.address[1]}:{secret}"

    def _serve(self, listener):
        while True:
            try:
                with listener.accept() as line:
                    if line.poll(5):
                        line.send_bytes(json.dumps(self._answer(line.recv_bytes(4096))).encode())
            except (AuthenticationError, EOFError, OSError):
                continue

    def _answer(self, message) -> dict:
        try:
            wish = json.loads(message)
            if wish["action"] == "connect":
                return self.connect(wish)
            return self.disconnect() if wish["action"] == "disconnect" else self.state()
        except Exception as error:  # the type only: the text could hold the login
            print("phone camera:", type(error).__name__, file=sys.stderr)
            return {"problem": "The camera program could not be started."}
