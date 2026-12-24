"""Sends events and heartbeats. Events wait in a queue until they are handled."""

import http.client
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


MAX_ANSWER_BYTES = 65_536
TOO_EARLY = 425


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following one would hand the node's key to another server."""

    def redirect_request(self, *_):
        return None


class HttpTransport:
    """An event counts as delivered only if the backend itself says so. Phone networks
    often answer in its place, for example with a login page and status 200."""

    _opener = urllib.request.build_opener(_NoRedirect)

    def __init__(self, base_url: str, key: str, timeout_s: float = 5.0):
        if not base_url.startswith(("https://", "http://")):
            raise ValueError("backend_url must start with http:// or https://")
        self._base = base_url.rstrip("/")
        self._key = key
        self._timeout = timeout_s
        self._clock_wrong = False

    def __call__(self, path: str, payload: dict) -> int:
        """Return the HTTP status. Raises OSError if the backend did not answer."""
        request = urllib.request.Request(
            self._base + path, json.dumps(payload).encode(),
            {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
        )
        try:
            try:
                response = self._opener.open(request, timeout=self._timeout)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                status, body = response.status, response.read(MAX_ANSWER_BYTES)
        except http.client.HTTPException as error:
            raise OSError(f"the answer was not valid HTTP ({type(error).__name__})") from None
        if status >= 500:
            return status
        try:
            answer = json.loads(body)
        except ValueError:
            answer = None
        if not self._from_backend(status, body, answer, payload):
            raise OSError(f"something else answered in place of the backend (HTTP {status})")
        if status >= 400:
            return self._refused(path, status, answer["error"])
        self._check_clock(answer)
        return status

    @staticmethod
    def _from_backend(status, body, answer, payload):
        if status >= 400:
            return isinstance(answer, dict) and isinstance(answer.get("error"), dict)
        if status == 201 and not body:
            return True
        return (status in (200, 201) and isinstance(answer, dict)
                and answer.get("event_id") == payload.get("event_id"))

    @staticmethod
    def _refused(path, status, error):
        code = str(error.get("code"))[:80]
        # The backend's messages name fields but never repeat their values.
        log.error("backend refused a request", extra={
            "path": path, "status": status, "code": code,
            "detail": str(error.get("message"))[:300]})
        # Happens when this node's clock is ahead. Later the same event is fine.
        return TOO_EARLY if code == "FUTURE_TIMESTAMP" else status

    def _check_clock(self, answer):
        offset = answer.get("clock_offset_s") if answer else None
        if isinstance(offset, (int, float)):
            wrong = abs(offset) > 5
            if wrong and not self._clock_wrong:
                log.warning("this node's clock is wrong", extra={"offset_s": offset})
            self._clock_wrong = wrong


class Publisher:
    """Background sender. Only the newest version of each event is kept."""

    def __init__(self, transport, heartbeat, heartbeat_s=5.0, max_pending=1000,
                 backoff_s=1.0, max_backoff_s=10.0, queue=None,
                 clock=lambda: datetime.now(timezone.utc)):
        self._transport, self._clock = transport, clock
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
            for event_id, reason in self._queue.put(event, self._clock()):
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
        beat_ok = True
        while True:
            with self._cond:
                self._cond.wait_for(
                    lambda: self._stopping or len(self._queue),
                    max(0.0, next_heartbeat - time.monotonic()),
                )
                if self._stopping:
                    return
            # First, so that an event the backend cannot store does not hide the node.
            if time.monotonic() >= next_heartbeat:
                beat_ok = self._guarded(self._send_heartbeat)
                next_heartbeat = time.monotonic() + self._heartbeat_s
            if beat_ok and self._guarded(self._send_oldest_event):
                delay = self._backoff_s
                continue
            pause = delay * random.uniform(0.5, 1.0)
            if beat_ok:
                pause = min(pause, self._heartbeat_s)
            else:
                next_heartbeat = 0.0  # try it again after the pause
            with self._cond:
                self._cond.wait_for(lambda: self._stopping, pause)
            delay = min(delay * 2, self._max_backoff_s)

    def _guarded(self, action) -> bool:
        """This thread must never end by itself: nothing would be sent any more."""
        try:
            return action()
        except Exception:
            log.exception("sending failed unexpectedly; trying again")
            self.failures += 1
            return False

    def _send_heartbeat(self) -> bool:
        try:
            payload = self._heartbeat()
        except Exception:  # hazards matter more than the node's own status
            log.exception("the heartbeat could not be made")
            return True
        return self._send("/api/v1/nodes/heartbeat", payload) is not None

    def _send_oldest_event(self) -> bool:
        with self._cond:
            item = None if self._stopping else self._queue.next()
        if item is None:
            return True
        key, event = item
        if datetime.fromisoformat(event["expires_at"]) <= self._clock():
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
        return True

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
        failed = status is None or status >= 500 or status in (401, 403)
        self.reachable = not failed
        if failed or status in (TOO_EARLY, 429):  # it answered, but wants us to wait
            self.failures += 1
            return None
        if status >= 400:
            log.error("backend rejected %s with HTTP %s", path, status)
        return status
