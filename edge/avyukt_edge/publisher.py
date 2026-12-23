"""Sends events and heartbeats, holding a bounded backlog while offline."""

import json
import logging
import random
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from datetime import datetime, timezone

log = logging.getLogger(__name__)


class HttpTransport:
    def __init__(self, base_url: str, key: str, timeout_s: float = 5.0):
        if not base_url.startswith(("https://", "http://")):
            raise ValueError("backend_url must start with http:// or https://")
        self._base = base_url.rstrip("/")
        self._key = key
        self._timeout = timeout_s

    def __call__(self, path: str, payload: dict) -> int:
        """Return the HTTP status. Raises OSError if there was no response."""
        request = urllib.request.Request(
            self._base + path, json.dumps(payload).encode(),
            {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return response.status
        except urllib.error.HTTPError as error:
            with error:
                return error.code


class Publisher:
    """Background sender. Only the newest version of each event is kept."""

    def __init__(self, transport, heartbeat, heartbeat_s=5.0, max_pending=100,
                 backoff_s=1.0, max_backoff_s=30.0):
        self._transport = transport
        self._heartbeat = heartbeat  # returns the current heartbeat payload
        self._heartbeat_s = heartbeat_s
        self._max_pending = max_pending
        self._backoff_s, self._max_backoff_s = backoff_s, max_backoff_s
        self._pending: OrderedDict[str, dict] = OrderedDict()
        self._cond = threading.Condition()
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="publisher", daemon=True)
        self.failures = 0  # requests that got no usable answer
        self.rejected = 0  # events the backend refused
        self.discarded = 0  # events that expired or overflowed while waiting

    @property
    def pending(self) -> int:
        with self._cond:
            return len(self._pending)

    def publish(self, event: dict) -> None:
        with self._cond:
            self._pending[event["event_id"]] = event
            self._pending.move_to_end(event["event_id"])
            if len(self._pending) > self._max_pending:
                self._pending.popitem(last=False)
                self.discarded += 1
            self._cond.notify()

    def start(self):
        self._thread.start()

    def stop(self, flush_s: float = 3.0):
        """Give waiting events a short chance to be sent, then stop."""
        deadline = time.monotonic() + flush_s
        while self.pending and time.monotonic() < deadline:
            time.sleep(0.05)
        with self._cond:
            self._stopping = True
            self._cond.notify()
        self._thread.join(timeout=10)

    def _run(self):
        next_heartbeat = 0.0
        delay = self._backoff_s
        while True:
            with self._cond:
                self._cond.wait_for(
                    lambda: self._stopping or self._pending,
                    max(0.0, next_heartbeat - time.monotonic()),
                )
                if self._stopping:
                    return
            ok = self._send_events()
            if ok and time.monotonic() >= next_heartbeat:
                ok = self._send("/api/v1/nodes/heartbeat", self._heartbeat()) is not None
                next_heartbeat = time.monotonic() + self._heartbeat_s
            if ok:
                delay = self._backoff_s
                continue
            with self._cond:
                self._cond.wait_for(
                    lambda: self._stopping, delay * random.uniform(0.5, 1.0)
                )
            delay = min(delay * 2, self._max_backoff_s)

    def _send_events(self) -> bool:
        while True:
            with self._cond:
                if not self._pending or self._stopping:
                    return True
                event_id, event = next(iter(self._pending.items()))
            if datetime.fromisoformat(event["expires_at"]) <= datetime.now(timezone.utc):
                self.discarded += 1
            else:
                status = self._send("/api/v1/events", event)
                if status is None:
                    return False
                if status >= 400:
                    self.rejected += 1
            with self._cond:
                # A newer version may have been queued during the request.
                if self._pending.get(event_id) is event:
                    del self._pending[event_id]

    def _send(self, path, payload) -> int | None:
        """Status code, or None if it is worth retrying."""
        try:
            status = self._transport(path, payload)
        except OSError as error:
            log.warning("backend unreachable: %s", error)
            status = None
        if status is None or status >= 500 or status == 429:
            self.failures += 1
            return None
        if status >= 400:
            log.error("backend rejected %s with HTTP %s", path, status)
        return status
