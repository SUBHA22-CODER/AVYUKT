"""HTTP API and static pages.

    uvicorn --factory avyukt_backend.app:from_environment
"""

import hashlib
import hmac
import json
import logging
import math
import os
import re
import secrets
import threading
import time
import traceback
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Path as InPath, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.exceptions import HTTPException

from . import logs
from .matching import MatchingConfig, group_reports, match
from .schemas import (
    NAME_PATTERN, AnyEvent, Heartbeat, NodeRegistration, RiderPosition, StatusChange,
)
from .storage import RETENTION_S, EventConflict, open_storage

STATIC = Path(__file__).parent / "static"
MIN_SECRET_LENGTH = 16
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy":
        "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}
NameInPath = Annotated[str, InPath(pattern=NAME_PATTERN)]
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    node_keys: dict[str, str]  # node id -> key
    admin_token: str
    database: str = "avyukt.db"  # a file, or a postgresql:// address
    max_clock_skew_s: float = 10.0
    max_event_age_s: float = 120.0  # format 1.0 only; 2.0 may arrive late
    max_event_ttl_s: float = 600.0
    node_offline_after_s: float = 20.0
    max_body_bytes: int = 16_384
    node_requests_per_minute: int = 120
    # Per address. Several riders can share one behind a mobile network.
    rider_requests_per_minute: int = 600
    # Written by a camera program with --view. Shows people, so for the operator only.
    replay_file: str | None = None
    replay_video: str | None = None  # the recorded video itself, for smooth playing
    live_file: str | None = None  # the same for a live camera, with --live-view
    # Where scripts/run_dashboard.py picks up videos from the admin page. None: no uploads.
    replay_uploads: str | None = None
    max_upload_bytes: int = 500_000_000
    environment_file: str | None = None  # written by scripts/board_sensors.py
    # Port and secret of scripts/phone_control.py on this computer. None: no phone from the page.
    camera_control: str | None = None
    matching: MatchingConfig = field(default_factory=MatchingConfig)

    def __post_init__(self):
        if not self.node_keys:
            raise ValueError("at least one node key is required")
        if not all(re.fullmatch(NAME_PATTERN, name) for name in self.node_keys):
            raise ValueError("a node name may contain only letters, digits and _ . -")
        keys = [*self.node_keys.values(), self.admin_token]
        if any(len(key) < MIN_SECRET_LENGTH for key in keys):
            raise ValueError(f"keys must be at least {MIN_SECRET_LENGTH} characters")
        if len(set(keys)) != len(keys):
            raise ValueError("every node key and the admin token must be different")


def settings_from_environment() -> Settings:
    keys = {}
    for pair in filter(None, os.environ.get("AVYUKT_NODE_KEYS", "").split(",")):
        node_id, _, key = pair.strip().partition("=")
        if node_id in keys:
            raise ValueError("a node name is used twice in AVYUKT_NODE_KEYS")
        keys[node_id] = key
    return Settings(
        node_keys=keys,
        admin_token=os.environ.get("AVYUKT_ADMIN_TOKEN", ""),
        database=os.environ.get("AVYUKT_DATABASE", "avyukt.db"),
        replay_file=os.environ.get("AVYUKT_REPLAY_FILE") or None,
        replay_video=os.environ.get("AVYUKT_REPLAY_VIDEO") or None,
        live_file=os.environ.get("AVYUKT_LIVE_FILE") or None,
        replay_uploads=os.environ.get("AVYUKT_REPLAY_UPLOADS") or None,
        environment_file=os.environ.get("AVYUKT_ENVIRONMENT_FILE") or None,
        camera_control=os.environ.get("AVYUKT_CAMERA_CONTROL") or None,
    )


class PhoneLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    address: str = Field(min_length=1, max_length=100)
    user: str = Field(default="", max_length=100)
    password: SecretStr = Field(default=SecretStr(""), max_length=200)
    camera: Literal["fixed", "motorcycle"] = "fixed"
    road_top: int = Field(default=45, ge=0, le=90)


def _read_json(path: Path) -> dict | None:
    """Written by another program, which replaces it while we read."""
    for _ in range(5):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:
            time.sleep(0.01)
        except (OSError, ValueError):
            break
    return None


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


def _fingerprint(key: str) -> str:
    # Keys are long and random, so a plain hash cannot be guessed back.
    return hashlib.sha256(key.encode()).hexdigest()


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="milliseconds")


def _readable(event) -> dict:
    """Epoch seconds to text, for the operator pages."""
    times = ("first_observed_at", "observed_at", "expires_at", "received_at")
    return event | {name: _iso(event[name]) for name in times} | {
        "history": [step | {"at": _iso(step["at"])} for step in event["history"]]}


def _rider_message(event) -> str:
    if event["event_type"] == "stationary_obstruction":
        return "Caution. Possible stationary obstruction ahead."
    if event["visibility_class"] == "SEVERE":
        return "Caution. Visibility is severely reduced ahead."
    return "Caution. Visibility is reduced ahead."


def create_app(settings: Settings, clock=time.time) -> FastAPI:
    store = open_storage(settings.database)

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
        try:
            response = await _guarded(request, call_next)
        except Exception as error:
            # The place and the type only: the text may hold a position.
            place = traceback.extract_tb(error.__traceback__)[-1]
            log.error("internal error", extra={
                "reason": type(error).__name__,
                "place": f"{Path(place.filename).name}:{place.lineno}"})
            response = _error(500, "INTERNAL_ERROR", "the server has a fault")
        response.headers.update(SECURITY_HEADERS)
        if request.url.path in ("/replay", "/admin"):  # they play a video they fetched
            response.headers["Content-Security-Policy"] += "; media-src blob:"
        # The path only: bodies and query values may hold a position.
        # The replay page asks several times a second; that would bury everything else.
        often = request.url.path in ("/api/v1/replay", "/api/v1/live", "/api/v1/live/camera",
                                     "/api/v1/environment")
        level = logging.DEBUG if often else logging.INFO
        log.log(level, "request", extra={
            "method": request.method, "path": request.url.path,
            "status": response.status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        })
        return response

    async def _guarded(request: Request, call_next):
        if request.method in ("POST", "PATCH"):
            length = request.headers.get("content-length", "")
            # With a chunked body the stated length means nothing.
            if not length.isdigit() or "transfer-encoding" in request.headers:
                return _error(411, "LENGTH_REQUIRED", "Content-Length is required")
            upload = settings.replay_uploads and request.url.path == "/api/v1/replay/video"
            if int(length) > (settings.max_upload_bytes if upload else settings.max_body_bytes):
                return _error(413, "PAYLOAD_TOO_LARGE", "request body is too large")
        return await call_next(request)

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

    async def database_error(_, error):
        # The type only: the text can hold the address, the password or a position.
        log.error("database error", extra={"reason": type(error).__name__})
        return _error(503, "DATABASE_UNAVAILABLE", "nothing was stored")

    for kind in store.errors:
        app.add_exception_handler(kind, database_error)

    def node_auth(request: Request) -> str:
        token = _bearer(request)
        found = None
        for node_id, key in settings.node_keys.items():
            if _same(token, key):
                found = node_id
        if found is None and token:
            found = store.node_for_key(_fingerprint(token))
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

    @app.get("/api/v1/health/live")
    def live():
        """The program is running. Says nothing about the database."""
        return {"status": "ok"}

    @app.get("/api/v1/health/ready")
    def ready():
        """The database answers and has the tables this version needs."""
        store.check()
        return {"status": "ok"}

    @app.post("/api/v1/nodes/register", status_code=201, dependencies=[Depends(admin_auth)])
    def register(node: NodeRegistration):
        key = secrets.token_urlsafe(32)
        if node.node_id in settings.node_keys or not store.add_node_key(
                node.node_id, _fingerprint(key), clock()):
            raise ApiError(409, "NODE_EXISTS", "the node already has a key; revoke it first")
        log.info("node registered", extra={"node_id": node.node_id})
        # Shown once. Only its fingerprint is stored.
        return {"node_id": node.node_id, "key": key}

    @app.delete("/api/v1/nodes/{node_id}/key", dependencies=[Depends(admin_auth)])
    def revoke(node_id: NameInPath, hazards: Literal["keep", "retract"] = "keep"):
        """Hazards stay by default: a key is often only replaced, and they may be true."""
        found = store.remove_node_key(node_id, clock(), hazards == "retract")
        if found is None:
            raise ApiError(404, "NODE_NOT_FOUND", "no registered node has this name")
        live, retracted = found
        log.info("node key revoked", extra={
            "node_id": node_id, "hazards_live": live, "hazards_retracted": retracted})
        return {"node_id": node_id, "result": "revoked",
                "hazards_live": live, "hazards_retracted": retracted}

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
        # Nodes that send format 2.0 keep events while offline. A late one still warns
        # riders if it has not expired, and is history if it has.
        may_be_late = event.schema_version == "2.0"
        if expires <= now and not may_be_late:
            raise ApiError(410, "EVENT_EXPIRED", "the event has already expired")
        if now - observed > (RETENTION_S if may_be_late else settings.max_event_age_s):
            raise ApiError(410, "EVENT_TOO_OLD", "the observation is too old")
        if expires - observed > settings.max_event_ttl_s:
            raise ApiError(422, "TTL_TOO_LONG", "expires_at is too far ahead")
        try:
            outcome = store.save_event(event, now)
        except EventConflict as conflict:
            raise ApiError(409, conflict.code, str(conflict)) from None
        response.status_code = 201 if outcome == "created" else 200
        if outcome == "created" and expires <= now:
            outcome = "stored_expired"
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
        live_events = store.live_events_near(rider.latitude, rider.longitude, radius, now)
        for event in group_reports(live_events, config):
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
                "reports": event["reports"],
                "message": _rider_message(event),
                "confidence": event["confidence"],
                "distance_m": round(result.distance_m, -1),
                # For the map. Relative to the rider: the position itself is not sent.
                "bearing_deg": round(result.bearing_deg) % 360,
                "location_accuracy_m": event["location_accuracy_m"],
                "road_direction_deg": event["road_direction_deg"],
                "affects_all_directions": event["affects_all_directions"],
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
        reported = store.nodes()
        registered = {*settings.node_keys, *store.registered_nodes()}
        never = sorted(registered - {node["node_id"] for node in reported})
        return {"never_reported": never, "nodes": [
            node | {
                "last_seen": _iso(node["last_seen"]),
                "last_seen_age_s": round(now - node["last_seen"], 1),
                "clock_offset_s": round(
                    datetime.fromisoformat(node["sent_at"]).timestamp() - node["last_seen"], 1),
                "registered": node["node_id"] in registered,
                "online": now - node["last_seen"] <= settings.node_offline_after_s,
            }
            for node in reported
        ]}

    @app.get("/api/v1/events", dependencies=[Depends(admin_auth)])
    def events(status: Literal["active", "closed"] | None = None):
        active = None if status is None else status == "active"
        return {"events": [_readable(e) for e in store.recent_events(clock(), 100, active)]}

    @app.get("/api/v1/events/{event_id}", dependencies=[Depends(admin_auth)])
    def event_detail(event_id: NameInPath):
        found = store.event(event_id, clock())
        if found is None:
            raise ApiError(404, "EVENT_NOT_FOUND", "no such event")
        return {"event": _readable(found)}

    @app.patch("/api/v1/events/{event_id}/status", dependencies=[Depends(admin_auth)])
    def change_status(event_id: NameInPath, change: StatusChange):
        try:
            found = store.close_event(event_id, change.state, clock())
        except EventConflict as conflict:
            raise ApiError(409, conflict.code, str(conflict)) from None
        if found is None:
            raise ApiError(404, "EVENT_NOT_FOUND", "no such event")
        log.info("event closed by operator", extra={"event_id": event_id, "state": change.state})
        return {"event": _readable(found)}

    @app.get("/api/v1/replay", dependencies=[Depends(admin_auth)])
    def replay():
        """The latest picture of a recorded video and what the camera program made of it."""
        return latest_view(settings.replay_file) or _error(
            404, "NO_REPLAY", "no recorded video is being replayed")

    @app.get("/api/v1/live", dependencies=[Depends(admin_auth)])
    def live_view():
        """The same for a live camera."""
        return latest_view(settings.live_file) or _error(
            404, "NO_LIVE_CAMERA", "no live camera is connected")

    @app.get("/api/v1/environment", dependencies=[Depends(admin_auth)])
    def environment():
        """What the board's sensors measure now: light, temperature and pressure."""
        return latest_view(settings.environment_file) or _error(
            404, "NO_SENSORS", "no sensor board is set up")

    def this_computer_only(request: Request) -> None:
        """The phone's password must not cross the Wi-Fi: the page is not encrypted."""
        if request.client.host not in ("127.0.0.1", "::1"):
            raise ApiError(403, "THIS_COMPUTER_ONLY",
                           "a camera can be connected only on the laptop itself")

    def camera_control(**wish) -> dict:
        if not settings.camera_control:
            raise ApiError(404, "NO_CAMERA_CONTROL", "this server cannot connect a camera")
        port, _, secret = settings.camera_control.partition(":")
        try:
            with Client(("127.0.0.1", int(port)), authkey=secret.encode()) as line:
                line.send_bytes(json.dumps(wish).encode())
                if not line.poll(25):
                    raise EOFError
                answer = json.loads(line.recv_bytes())
        except (OSError, EOFError, AuthenticationError):
            raise ApiError(503, "NO_CAMERA_CONTROL", "the dashboard program does not answer") \
                from None
        if "problem" in answer:
            raise ApiError(409, "CAMERA_PROBLEM", answer["problem"])
        return answer

    CAMERA = {"dependencies": [Depends(admin_auth), Depends(this_computer_only)]}

    @app.post("/api/v1/live/camera", **CAMERA)
    def connect_camera(login: PhoneLogin):
        """Check the phone's stream and start analysing it. The login is not stored."""
        return camera_control(action="connect", **login.model_dump() | {
            "password": login.password.get_secret_value()})

    @app.delete("/api/v1/live/camera", **CAMERA)
    def disconnect_camera():
        return camera_control(action="disconnect")

    @app.get("/api/v1/live/camera", **CAMERA)
    def camera_state():
        return camera_control(action="state")

    def latest_view(file) -> Response | None:
        content = None
        for _ in range(5 if file else 0):
            try:
                changed = os.path.getmtime(file)
                content = Path(file).read_bytes()
                break
            except PermissionError:  # Windows: it is just being replaced
                time.sleep(0.01)
            except OSError:
                break
        if content is None:
            return None
        age = max(0.0, time.time() - changed)
        return Response(content, media_type="application/json", headers={"X-Age-S": f"{age:.1f}"})

    @app.get("/api/v1/replay/video", dependencies=[Depends(admin_auth)])
    def replay_video():
        video = settings.replay_video
        if settings.replay_uploads:
            uploaded = _read_json(Path(settings.replay_uploads) / "current.json")
            if uploaded:
                video = Path(settings.replay_uploads) / uploaded["file"]
        if not video or not Path(video).is_file():
            raise ApiError(404, "NO_REPLAY", "no recorded video is being replayed")
        return FileResponse(video)

    @app.post("/api/v1/replay/video", status_code=202, dependencies=[Depends(admin_auth)])
    async def upload_video(
        request: Request, camera: Literal["fixed", "motorcycle"],
        kind: Literal["mp4", "mov", "m4v", "webm", "mkv", "avi", "3gp"],
        road_top: Annotated[int, Query(ge=0, le=90)] = 45,
    ):
        """Keep the video on this computer and ask the dashboard program to play it.
        road_top: fixed cameras only, where the road begins, in % from the top."""
        if not settings.replay_uploads:
            raise ApiError(404, "UPLOADS_OFF", "videos cannot be uploaded to this server")
        folder, name = Path(settings.replay_uploads), secrets.token_hex(8)
        part, size = folder / f"{name}.part", 0
        try:
            with part.open("wb") as file:
                async for chunk in request.stream():
                    size += len(chunk)
                    await run_in_threadpool(file.write, chunk)
            if size == 0:
                raise ApiError(422, "INVALID_PAYLOAD", "the video is empty")
            part.replace(folder / f"{name}.{kind}")
        finally:
            part.unlink(missing_ok=True)
        ask_for({"id": name, "file": f"{name}.{kind}", "camera": camera, "road_top": road_top})
        log.info("video uploaded")
        return {"id": name}

    def ask_for(wish):
        spare = Path(settings.replay_uploads) / "request.new"
        spare.write_text(json.dumps(wish))
        spare.replace(spare.with_suffix(".json"))

    @app.get("/api/v1/replay/demos", dependencies=[Depends(admin_auth)])
    def demos():
        """The demonstrations whose video is on this computer."""
        found = settings.replay_uploads and _read_json(Path(settings.replay_uploads) / "demos.json")
        return found or {"demos": []}

    @app.post("/api/v1/replay/demos/{demo}", status_code=202, dependencies=[Depends(admin_auth)])
    def start_demo(demo: NameInPath):
        if demo not in demos()["demos"]:
            raise ApiError(404, "NO_SUCH_DEMO", "this demonstration is not on this computer")
        name = secrets.token_hex(8)
        ask_for({"id": name, "demo": demo})
        return {"id": name}

    @app.get("/api/v1/replay/upload", dependencies=[Depends(admin_auth)])
    def upload_status():
        if not settings.replay_uploads:
            raise ApiError(404, "UPLOADS_OFF", "videos cannot be uploaded to this server")
        return _read_json(Path(settings.replay_uploads) / "status.json") or {"state": "NONE"}

    @app.get("/admin", include_in_schema=False)
    def admin_page():
        return FileResponse(STATIC / "admin.html")

    @app.get("/admin/live", include_in_schema=False)
    def live_page():
        return FileResponse(STATIC / "live.html")

    @app.get("/replay", include_in_schema=False)
    def replay_page():
        return FileResponse(STATIC / "replay.html")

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
    logs.configure([*settings.node_keys.values(), settings.admin_token,
                    urlsplit(settings.database).password])
    return create_app(settings)
