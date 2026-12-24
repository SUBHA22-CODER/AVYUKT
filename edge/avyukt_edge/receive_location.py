"""Takes the phone's position over the local network and writes the node's location file.

    python -m avyukt_edge.receive_location --output ../location.json --host 0.0.0.0

The token is read from AVYUKT_PHONE_TOKEN. The phone app sends each fix as a POST to
/location: {"lat", "lon", "acc", "spd", "dir", "time"}, in degrees, metres, m/s and
seconds since 1970. docs/PHONE_SETUP.md has the settings for the phone.

This is plain HTTP, so use it only on your own hotspot. Positions are not logged, and
only the latest one is kept.
"""

import argparse
import hmac
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import logs
from .location import parse_fix
from .sensors import write_reading

log = logging.getLogger(__name__)
MAX_BODY = 2048
MAX_DISCARD = 65536
MAX_AHEAD_S = 60  # a phone clock further ahead than this is wrong


def reading_from(body: bytes) -> tuple[float, dict]:
    """(time of the fix, content for the location file). Raises ValueError."""
    data = json.loads(body.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    taken = data.get("time")
    if isinstance(taken, bool) or not isinstance(taken, (int, float)):
        raise ValueError("time")
    if not 0 < taken <= time.time() + MAX_AHEAD_S:
        raise ValueError("time")
    reading = {
        "latitude": data.get("lat"), "longitude": data.get("lon"), "accuracy_m": data.get("acc"),
        "speed_mps": data.get("spd"),
        # Android gives 0.0 when it does not know the heading, which would mean north.
        "heading_deg": data.get("dir") or None,
        "timestamp": datetime.fromtimestamp(taken, timezone.utc).isoformat(),
    }
    if parse_fix(reading) is None:
        raise ValueError("position")
    return taken, reading


def make_server(host, port, token, path) -> ThreadingHTTPServer:
    expected = f"Bearer {token}".encode()
    lock, latest = threading.Lock(), [0.0]

    class Handler(BaseHTTPRequestHandler):
        timeout = 10  # a silent caller does not hold a thread for ever

        def do_POST(self):
            given = self.headers.get("Authorization", "").encode("latin-1", "replace")
            try:
                size = int(self.headers.get("Content-Length", 0))
            except ValueError:
                size = -1
            if not 0 <= size <= MAX_BODY:
                self.close_connection = True
                # Closing with unread data would drop the connection before the answer.
                self.rfile.read(min(max(size, 0), MAX_DISCARD))
                return self._answer(413)
            body = self.rfile.read(size)
            if not hmac.compare_digest(given, expected):
                return self._answer(401)
            if self.path != "/location":
                return self._answer(404)
            try:
                taken, reading = reading_from(body)
            except (ValueError, OverflowError, OSError, RecursionError):
                return self._answer(400)
            with lock:
                if taken >= latest[0]:
                    try:
                        write_reading(path, reading)
                    except OSError as error:
                        log.error("location file cannot be written: %s", type(error).__name__)
                        return self._answer(500)
                    latest[0] = taken
            self._answer(204)

        def _answer(self, status):
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):  # the default would write addresses to the terminal
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", required=True, help="the node's location_file")
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 to reach it from a phone")
    parser.add_argument("--port", type=int, default=8070)
    args = parser.parse_args(argv)
    token = os.environ.get("AVYUKT_PHONE_TOKEN", "")
    logs.configure([token])
    if len(token) < 16:
        parser.error("set AVYUKT_PHONE_TOKEN to at least 16 characters")
    server = make_server(args.host, args.port, token, args.output)
    log.info("waiting for the phone on port %d", args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
