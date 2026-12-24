"""Sends events and heartbeats. Events wait in a queue until they are handled."""

import json
import logging
import random
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

from .queue import EventQueue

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

    def __init__(self, transport, heartbeat, heartbeat_s=5.0, max_pending=1000,
                 backoff_s=1.0, max_backoff_s=30.0, queue=None):
        self._transport = transport
        self._heartbeat = heartbeat  # returns the current heartbeat payload
        self._heartbeat_s = heartbeat_s
        self._backoff_s, self._max_backoff_s = backoff_s, max_backoff_s
        # "or" would be wrong here: an empty queue counts as false.
        self._queue = EventQueue(max_events=max_pending) if queue is None else queue
        self._cond = threading.Condition()
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="publisher", daemon=True)
        self.failures = 0  # requests that got no usable answer
        self.rejected = 0  # events the backend refused
        self.discarded = 0  # events that expired or overflowed while waiting
        self.reachable = None  # whether the last request got a usable answer

    @property
    def pending(self) -> int:
        with self._cond:
            return len(self._queue)

    @property
    def queue_problem(self) -> str | None:
        return self._queue.problem

    def publish(self, event: dict) -> None:
        with self._cond:
            for event_id, reason in self._queue.put(event, datetime.now(timezone.utc)):
                self._discard(event_id, reason)
            self._cond.notify()

    def _discard(self, event_id, reason):
        self.discarded += 1
        log.warning("event dropped", extra={"event_id": event_id, "reason": reason})

    def start(self):
        self._thread.start()

    def stop(self, flush_s: float = 3.0):
        """Give waiting events a short chance to be sent, then stop. The rest stay queued."""
        deadline = time.monotonic() + flush_s
        while self.pending and time.monotonic() < deadline:
            time.sleep(0.05)
        with self._cond:
            self._stopping = True
            self._cond.notify()
        self._thread.join(timeout=10)
        if not self._thread.is_alive():
            with self._cond:
                self._queue.close()

    def _run(self):
        next_heartbeat = 0.0
        delay = self._backoff_s
        while True:
            with self._cond:
                self._cond.wait_for(
                    lambda: self._stopping or len(self._queue),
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
                item = None if self._stopping else self._queue.next()
                if item is None:
                    return True
                key, event = item
            if datetime.fromisoformat(event["expires_at"]) <= datetime.now(timezone.utc):
                self._discard(event["event_id"], "EXPIRED")
            else:
                status = self._send("/api/v1/events", event)
                if status is None:
                    return False
                if status >= 400:
                    self.rejected += 1
                    log.error("event dropped", extra={
                        "event_id": event["event_id"], "reason": f"REFUSED_{status}"})
            with self._cond:
                self._queue.remove(key)

    def _send(self, path, payload) -> int | None:
        """Status code, or None if it is worth retrying."""
        try:
            status = self._transport(path, payload)
        except OSError as error:
            log.warning("backend unreachable: %s", error)
            status = None
        if status in (401, 403):
            log.error("backend refused this node's key; events are kept", extra={"path": path})
        # A wrong key can be corrected, so it is no reason to lose events.
        self.reachable = not (status is None or status >= 500 or status in (401, 403, 429))
        if not self.reachable:
            self.failures += 1
            return None
        if status >= 400:
            log.error("backend rejected %s with HTTP %s", path, status)
        return status
