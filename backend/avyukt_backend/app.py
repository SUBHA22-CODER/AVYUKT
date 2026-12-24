"""HTTP API and static pages.

    uvicorn --factory avyukt_backend.app:from_environment
"""

import hmac
import logging
import math
import os
import sqlite3
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from . import logs
from .matching import MatchingConfig, match
from .schemas import AnyEvent, Heartbeat, RiderPosition
from .store import EventConflict, Store

STATIC = Path(__file__).parent / "static"
MIN_SECRET_LENGTH = 16
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    node_keys: dict[str, str]  # node id -> key
    admin_token: str
    database: str = "avyukt.db"
    max_clock_skew_s: float = 10.0
    max_event_age_s: float = 120.0
    max_event_ttl_s: float = 600.0
    node_offline_after_s: float = 20.0
    max_body_bytes: int = 16_384
    node_requests_per_minute: int = 120
    # Per address. Several riders can share one behind a mobile network.
    rider_requests_per_minute: int = 600
    matching: MatchingConfig = field(default_factory=MatchingConfig)

    def __post_init__(self):
        if not self.node_keys:
            raise ValueError("at least one node key is required")
        secrets = [*self.node_keys.values(), self.admin_token]
        if any(len(secret) < MIN_SECRET_LENGTH for secret in secrets):
            raise ValueError(f"keys must be at least {MIN_SECRET_LENGTH} characters")
        if len(set(secrets)) != len(secrets):
            raise ValueError("every node key and the admin token must be different")


def settings_from_environment() -> Settings:
    keys = {}
    for pair in filter(None, os.environ.get("AVYUKT_NODE_KEYS", "").split(",")):
        node_id, _, key = pair.strip().partition("=")
        keys[node_id] = key
    return Settings(
        node_keys=keys,
        admin_token=os.environ.get("AVYUKT_ADMIN_TOKEN", ""),
        database=os.environ.get("AVYUKT_DATABASE", "avyukt.db"),
    )


class ApiError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


class RateLimiter:
    """Sliding one-minute window per caller, in memory."""

    MAX_CALLERS = 10_000

    def __init__(self, limit, clock):
        self._limit, self._clock = limit, clock
        self._calls: dict[str, deque] = {}
        self._lock = threading.Lock()

    def check(self, caller):
        now = self._clock()
        with self._lock:
            if len(self._calls) >= self.MAX_CALLERS and caller not in self._calls:
                self._calls = {
                    k: v for k, v in self._calls.items() if v and now - v[-1] < 60
                }
                if len(self._calls) >= self.MAX_CALLERS:
                    raise ApiError(429, "RATE_LIMITED", "server is busy")
            calls = self._calls.setdefault(caller, deque())
            while calls and now - calls[0] >= 60:
                calls.popleft()
            if len(calls) >= self._limit:
                raise ApiError(429, "RATE_LIMITED", "too many requests")
            calls.append(now)


def _error(status, code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, status)


def _bearer(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" else ""


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="milliseconds")


def _rider_message(event) -> str:
    if event["event_type"] == "stationary_obstruction":
        return "Caution. Possible stationary obstruction ahead."
    if event["visibility_class"] == "SEVERE":
        return "Caution. Visibility is severely reduced ahead."
    return "Caution. Visibility is reduced ahead."


def create_app(settings: Settings, clock=time.time) -> FastAPI:
    store = Store(settings.database)

    @asynccontextmanager
    async def lifespan(_):
        yield
        store.close()

    app = FastAPI(
        title="AVYUKT", version="0.1.0", lifespan=lifespan,
        docs_url=None, redoc_url=None, openapi_url=None,
    )
    limiter = RateLimiter(settings.node_requests_per_minute, clock)
    rider_limiter = RateLimiter(settings.rider_requests_per_minute, clock)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        started = time.perf_counter()
        response = await _guarded(request, call_next)
        # The path only: bodies and query values may hold a position.
        log.info("request", extra={
            "method": request.method, "path": request.url.path,
            "status": response.status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        })
        return response

    async def _guarded(request: Request, call_next):
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdigit():
                return _error(411, "LENGTH_REQUIRED", "Content-Length is required")
            if int(length) > settings.max_body_bytes:
                return _error(413, "PAYLOAD_TOO_LARGE", "request body is too large")
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    @app.exception_handler(ApiError)
    async def api_error(_, error: ApiError):
        return _error(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, error: RequestValidationError):
        # Names the fields but does not echo values, which may be a location.
        problems = [
            f"{'.'.join(str(p) for p in e['loc'][1:]) or 'body'}: {e['msg']}"
            for e in error.errors()[:5]
        ]
        return _error(422, "INVALID_PAYLOAD", "; ".join(problems))

    @app.exception_handler(HTTPException)
    async def http_error(_, error: HTTPException):
        return _error(error.status_code, "HTTP_ERROR", str(error.detail))

    @app.exception_handler(sqlite3.Error)
    async def database_error(_, error):
        log.error("database error", extra={"reason": str(error)})
        return _error(503, "DATABASE_UNAVAILABLE", "nothing was stored")

    def node_auth(request: Request) -> str:
        token = _bearer(request)
        found = None
        for node_id, key in settings.node_keys.items():
            if _same(token, key):
                found = node_id
        if found is None:
            limiter.check(f"bad-key:{request.client.host}")
            raise ApiError(401, "UNAUTHORIZED", "unknown node key")
        limiter.check(f"node:{found}")
        return found

    def admin_auth(request: Request) -> None:
        if not _same(_bearer(request), settings.admin_token):
            limiter.check(f"bad-key:{request.client.host}")
            raise ApiError(401, "UNAUTHORIZED", "admin token required")

    def own_node(authenticated, claimed):
        if authenticated != claimed:
            raise ApiError(403, "WRONG_NODE", "the key belongs to another node")

    @app.get("/api/v1/health")
    def health():
        store.check()
        return {"status": "ok", "time": _iso(clock())}

    @app.post("/api/v1/nodes/heartbeat")
    def heartbeat(beat: Heartbeat, node_id: str = Depends(node_auth)):
        own_node(node_id, beat.node_id)
        now = clock()
        store.save_heartbeat(beat, now)
        # Lets an operator notice a wrong clock on the node.
        return {"status": "ok", "clock_offset_s": round(beat.sent_at.timestamp() - now, 3)}

    @app.post("/api/v1/events")
    def submit(event: AnyEvent, response: Response, node_id: str = Depends(node_auth)):
        own_node(node_id, event.node_id)
        now = clock()
        observed, expires = event.observed_at.timestamp(), event.expires_at.timestamp()
        if max(observed, event.created_at.timestamp()) > now + settings.max_clock_skew_s:
            raise ApiError(422, "FUTURE_TIMESTAMP", "observed in the future; check the node clock")
        if expires <= now:
            raise ApiError(410, "EVENT_EXPIRED", "the event has already expired")
        if now - observed > settings.max_event_age_s:
            raise ApiError(410, "EVENT_TOO_OLD", "the observation is too old")
        if expires - observed > settings.max_event_ttl_s:
            raise ApiError(422, "TTL_TOO_LONG", "expires_at is too far ahead")
        try:
            outcome = store.save_event(event, now)
        except EventConflict as conflict:
            raise ApiError(409, conflict.code, str(conflict)) from None
        response.status_code = 201 if outcome == "created" else 200
        log.info("event stored", extra={
            "event_id": str(event.event_id), "node_id": event.node_id,
            "event_type": event.event_type.value, "state": event.validation_state.value,
            "result": outcome,
        })
        return {"event_id": str(event.event_id), "result": outcome}

    @app.post("/api/v1/events/nearby")
    def nearby(rider: RiderPosition, request: Request):
        """POST keeps the rider's position out of URLs and logs. It is not stored."""
        rider_limiter.check(request.client.host)
        now = clock()
        config = settings.matching
        radius = config.warning_distance_m + 200
        found = []
        for event in store.live_events_near(rider.latitude, rider.longitude, radius, now):
            result = match(rider, event, config)
            if result is None:
                continue
            found.append({
                "event_id": event["event_id"],
                "event_type": event["event_type"],
                "validation_state": event["state"],
                "visibility_class": event["visibility_class"],
                "severity": event["severity"],
                "location_quality": event["location_quality"],
                "simulated": event["simulated"],
                "message": _rider_message(event),
                "confidence": event["confidence"],
                "distance_m": round(result.distance_m, -1),
                "match": result.certainty,
                "match_reasons": result.reasons,
                "alert": result.alert,
                "age_s": round(max(0.0, now - event["observed_at"]), 1),
                "expires_in_s": math.floor(event["expires_at"] - now),
            })
        found.sort(key=lambda e: (not e["alert"], e["distance_m"]))
        nodes = store.nodes_near(
            rider.latitude, rider.longitude, radius, now - settings.node_offline_after_s
        )
        if any(node["camera_state"] == "ONLINE" for node in nodes):
            coverage = "ACTIVE"
        else:
            coverage = "DEGRADED" if nodes else "NONE"
        return {"server_time": _iso(now), "coverage": coverage, "events": found}

    @app.get("/api/v1/nodes", dependencies=[Depends(admin_auth)])
    def nodes():
        now = clock()
        return {"nodes": [
            node | {
                "last_seen": _iso(node["last_seen"]),
                "last_seen_age_s": round(now - node["last_seen"], 1),
                "online": now - node["last_seen"] <= settings.node_offline_after_s,
            }
            for node in store.nodes()
        ]}

    @app.get("/api/v1/events", dependencies=[Depends(admin_auth)])
    def events():
        now = clock()
        result = store.recent_events(now, 100)
        for event in result:
            for name in ("first_observed_at", "observed_at", "expires_at", "received_at"):
                event[name] = _iso(event[name])
            for step in event["history"]:
                step["at"] = _iso(step["at"])
        return {"events": result}

    @app.get("/", include_in_schema=False)
    def rider_page():
        return FileResponse(STATIC / "rider.html")

    @app.get("/console", include_in_schema=False)
    def console_page():
        return FileResponse(STATIC / "console.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def from_environment() -> FastAPI:
    settings = settings_from_environment()
    logs.configure([*settings.node_keys.values(), settings.admin_token])
    return create_app(settings)
