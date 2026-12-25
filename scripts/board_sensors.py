"""Brings the readings of the UNO Q's sensors to the dashboard, over SSH.

It only reads the file that the sensor app on the board writes. It starts nothing there and
loads no sketch. The board must prove its identity with the host key that this computer
already knows, and is never asked for with a password.
"""

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "edge"))
from avyukt_edge.sensors import SensorFile, write_reading  # noqa: E402

KEY = Path.home() / ".ssh" / "avyukt_uno_q"
SOURCE = "ArduinoApps/avyukt-sensors/data/sensors.json"
EVERY_S = 3  # the app measures about every 5 s
MAX_AGE_S = 30
AGAIN_S = 10


def addresses(board, own) -> list:
    """Where the board was, then the same last number in the network this computer is in now."""
    user, _, host = board.rpartition("@")
    parts = host.split(".")
    if not own or len(parts) != 4 or not all(p.isdigit() for p in parts):
        return [board]
    return list(dict.fromkeys(
        [board, f"{user}@{own.rpartition('.')[0]}.{parts[3]}"]))


def ssh_program() -> str:
    """Git's own if there is one: Windows' refuses a key file that another account may read."""
    git = shutil.which("git")
    for folder in Path(git).parents if git else ():
        if (folder / "usr" / "bin" / "ssh.exe").is_file():
            return str(folder / "usr" / "bin" / "ssh.exe")
    return "ssh"


class BoardSensors:
    def __init__(self, board, folder, own_address=lambda: None):
        """board: {"board": "arduino@ADDRESS", "host_key": the address it was first seen at}"""
        self._board, self._own = board, own_address
        self._raw, self.output = Path(folder) / "sensors.json", Path(folder) / "environment.json"
        self._program, self._stop = None, threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def command(self, address) -> list:
        return [ssh_program(), "-i", str(KEY), "-o", "BatchMode=yes",
                "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
                "-o", f"HostKeyAlias={self._board['host_key']}",
                "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=5",
                "-o", "ServerAliveCountMax=2", address,
                f"while cat {SOURCE} && echo; do sleep {EVERY_S}; done"]

    def take(self, line):
        """One line from the board. Old or impossible values are left out by SensorFile."""
        try:
            reading = json.loads(line)
        except ValueError:
            reading = None
        write_reading(self._raw, reading)
        file = SensorFile(self._raw, MAX_AGE_S)
        self._write(board="CONNECTED", sensor=file.read(), light=file.read_light())

    def lost(self):
        self._write(board="NOT_REACHABLE", sensor=None, light=None)

    def _write(self, **content):
        for _ in range(50):
            try:
                return write_reading(self.output, content)
            except PermissionError:  # Windows: it is just being read
                self._stop.wait(0.02)

    def start(self):
        self.lost()
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            for address in addresses(self._board["board"], self._own()):
                try:
                    self._program = subprocess.Popen(
                        self.command(address), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
                    for line in self._program.stdout:
                        if line.strip():
                            self.take(line)
                except OSError as error:
                    print("sensors:", type(error).__name__, file=sys.stderr)
                self.lost()
                if self._stop.is_set():
                    return
            self._stop.wait(AGAIN_S)

    def stop(self):
        self._stop.set()
        if self._program and self._program.poll() is None:
            self._program.terminate()
        if self._thread.is_alive():
            self._thread.join(timeout=10)
        self.output.unlink(missing_ok=True)
