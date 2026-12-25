"""Node, fixed or on a motorcycle: camera in, hazard events and heartbeats out.

    python -m avyukt_edge.node --config ../config/node.json

The backend key is read from AVYUKT_NODE_KEY and the stream address from
AVYUKT_CAMERA_URL, or a recorded clip can be given with --file.
"""

import argparse
import json
import logging
import os
import re
import sys
import time
from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import psutil

from . import logs
from .camera import (
    CameraConfig, CameraReader, CameraState, NetworkStreamSource, VideoFileSource,
)
from .detection import YoloxDetector
from .events import EventLedger
from .haze import HazeConfig
from .health_events import HealthReporter, camera_fault, location_fault
from .location import LocationFile, RecordedLocation
from .mobile import MobilePipeline
from .motion import CameraGeometry
from .obstruction import ObstructionConfig, ObstructionMonitor
from .queue import EventQueue
from .publisher import HttpTransport, Publisher
from .replay_view import ReplayView
from .sensors import SensorFile
from .visibility import (
    VisibilityAnalyser, VisibilityClass, VisibilityConfig, VisibilityReference,
)
from .workload import Workload, chip_temperature, machine_name

VERSION = "0.1.0"
log = logging.getLogger(__name__)


FIXED_CAMERA_ONLY = (
    "latitude", "longitude", "road_direction_deg", "lane_polygon",
    "visibility_region", "visibility_reference",
)


@dataclass(frozen=True)
class NodeConfig:
    """A roadside node has a fixed camera; a mobile node rides on a motorcycle."""

    node_id: str
    latitude: float | None  # roadside only
    longitude: float | None  # roadside only
    backend_url: str
    label: str = ""
    mode: str = "roadside"
    camera_id: str = "camera-1"
    sample_fps: float = 5.0
    # Set for demos. Marks every event and heartbeat as not real.
    simulated: bool = False
    # Direction of travel, in degrees from north, of traffic in the watched lane.
    road_direction_deg: float | None = None
    # Polygons use 0-1 image coordinates: [[x, y], ...]
    lane_polygon: list | None = None
    visibility_region: list | None = None
    visibility_reference: Path | None = None
    model: Path | None = None
    sensor_file: Path | None = None
    # Mobile only: hfov_deg, height_m and horizon, and the file with the phone's GPS.
    camera: dict | None = None
    # Mobile only. False: the camera's place was not measured, so nothing is confirmed.
    camera_measured: bool | None = None
    location_file: Path | None = None
    haze: HazeConfig | None = None
    detector_runtime: str = "opencv"
    # Keeps unsent events through a restart. Without it they are in memory only.
    queue_file: Path | None = None
    visibility_confirm_s: float = 5.0
    obstruction: ObstructionConfig = ObstructionConfig()
    visibility: VisibilityConfig = VisibilityConfig()

    def __post_init__(self):
        for name in ("node_id", "camera_id"):
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", getattr(self, name)):
                raise ValueError(f"{name} may use letters, digits, '_', '.' and '-' only")
        if not re.match(r"https?://.", self.backend_url):
            raise ValueError("backend_url must start with http:// or https://")
        if not 0 < self.sample_fps <= 30:
            raise ValueError("sample_fps must be above 0 and at most 30")
        if not isinstance(self.simulated, bool):
            raise ValueError("simulated must be true or false")
        if self.camera_measured not in (None, True, False):
            raise ValueError("camera_measured must be true or false")
        if self.mode == "mobile":
            wrong = [n for n in FIXED_CAMERA_ONLY if getattr(self, n) is not None]
            if wrong:
                raise ValueError(f"only a fixed camera can use: {', '.join(wrong)}")
            CameraGeometry(**(self.camera or {}))
            return
        if self.mode != "roadside":
            raise ValueError("mode must be 'roadside' or 'mobile'")
        if any(v is not None for v in (
                self.camera, self.camera_measured, self.location_file, self.haze)):
            raise ValueError("camera, location_file and haze are for a moving camera only")
        if self.latitude is None or self.longitude is None:
            raise ValueError("a roadside node needs latitude and longitude")
        if not (-90 <= self.latitude <= 90 and -180 <= self.longitude <= 180):
            raise ValueError("node coordinates are out of range")
        if self.road_direction_deg is not None and not 0 <= self.road_direction_deg < 360:
            raise ValueError("road_direction_deg must be in [0, 360)")
        for name in ("lane_polygon", "visibility_region"):
            polygon = getattr(self, name)
            if polygon is not None:
                points = np.array(polygon, float)
                if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3:
                    raise ValueError(f"{name} needs at least three [x, y] points")
                if points.min() < 0 or points.max() > 1:
                    raise ValueError(f"{name} points must be between 0 and 1")

    @classmethod
    def load(cls, path):
        """Relative paths in the file are resolved from the file's folder."""
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        data = {"latitude": None, "longitude": None} | data
        for name in ("visibility_reference", "model", "sensor_file", "location_file", "queue_file"):
            if data.get(name):
                data[name] = path.parent / data[name]
        if data.get("haze") is not None:
            data["haze"] = HazeConfig(**data["haze"])
        data["obstruction"] = ObstructionConfig(**data.get("obstruction", {}))
        data["visibility"] = VisibilityConfig(**data.get("visibility", {}))
        return cls(**data)


class Pipeline:
    """Everything between a frame of a fixed camera and a published event."""

    def __init__(self, config: NodeConfig, publish, detector=None, reference=None):
        if config.mode != "roadside":
            raise ValueError("this pipeline assumes a fixed camera; it is wrong on a moving one")
        self._cfg = config
        self._detector = detector
        self._visibility = VisibilityAnalyser(config.visibility, reference)
        self._obstructions = ObstructionMonitor(config.obstruction, config.lane_polygon)
        self._ledger = EventLedger({
            "node_id": config.node_id, "latitude": config.latitude,
            "longitude": config.longitude,
            "road_direction_deg": config.road_direction_deg,
            "camera_id": config.camera_id, "simulated": config.simulated,
        }, publish)
        self._connection = None
        self._poor_since = None
        self._latencies = deque(maxlen=200)
        self.visibility = self._visibility.interrupted("NO_FRAMES")
        self.obstructions = []
        self.detections = []  # everything in the latest picture

    def latency_ms(self) -> tuple[float | None, float | None]:
        """Median and P95 processing time over the last 200 frames."""
        values = list(self._latencies)
        if not values:
            return None, None
        return tuple(round(float(v), 1) for v in np.percentile(values, (50, 95)))

    def idle(self, health) -> None:
        """No fresh frame arrived. Do not keep showing the last result."""
        if not health.usable:
            self._interrupt(health)

    def _interrupt(self, health):
        reason = f"CAMERA_{health.state.value}"
        self._obstructions.interrupt()
        self.obstructions = []
        self.detections = []
        self.visibility = self._visibility.interrupted(reason)
        self._poor_since = None

    def process(self, frame, health) -> None:
        started = time.perf_counter()
        now, seen_at = frame.timestamp, frame.received_at
        if frame.connection_id != self._connection:
            self._connection = frame.connection_id
            self._obstructions.interrupt()
        self._ledger.prune(seen_at)
        for key in self._obstructions.interrupted_keys:
            if not self._ledger.is_live(key, seen_at):
                self._obstructions.forget(key)

        # Dense fog itself causes LOW_DETAIL, so visibility may still judge it.
        low_detail = (
            health.state is CameraState.DEGRADED and health.reasons == ("LOW_DETAIL",)
        )
        if not (health.usable or low_detail):
            self._interrupt(health)
            return
        self.visibility = self._visibility.update(frame.image, now, low_detail)
        self._publish_visibility(now, seen_at)
        if low_detail:
            self._obstructions.interrupt()
            self.obstructions = []
            self.detections = []
        elif self._detector is not None:
            self._find_obstructions(frame.image, now, seen_at)
        self._latencies.append((time.perf_counter() - started) * 1000)

    def _publish_visibility(self, now, seen_at):
        result = self.visibility
        if result.visibility is VisibilityClass.CLEAR:
            self._poor_since = None
            self._ledger.clear("visibility", seen_at)
        elif result.visibility is VisibilityClass.UNKNOWN:
            self._poor_since = None  # not renewed, so it will expire
        else:
            if self._poor_since is None:
                self._poor_since = now
            if now - self._poor_since >= self._cfg.visibility_confirm_s:
                self._ledger.observe(
                    "visibility", "visibility_degradation", "CONFIRMED",
                    result.confidence, seen_at, VisibilityAnalyser.VERSION,
                    visibility_class=result.visibility.value,
                )

    def _find_obstructions(self, image, now, seen_at):
        # Fog can hide a vehicle that is still there.
        absence_reliable = self.visibility.visibility in (
            VisibilityClass.CLEAR, VisibilityClass.REDUCED
        )
        size = (image.shape[1], image.shape[0])
        self.detections = self._detector.detect(image)
        self.obstructions, cleared = self._obstructions.update(
            self.detections, size, now, absence_reliable
        )
        for key in cleared:
            self._ledger.clear(key, seen_at)
        for item in self.obstructions:
            self._ledger.observe(
                item.key, "stationary_obstruction", item.stage.value,
                item.confidence, seen_at, self._detector.version,
                object_label=item.label, lane_occupied=item.lane_occupied,
            )


class Node:
    def __init__(self, config: NodeConfig, source, transport, location=None, view=None,
                 live_view=False):
        """location replaces the settings' location_file, for recorded rides. view: the
        file for the replay page."""
        self._cfg = config
        mobile = config.mode == "mobile"
        detector = None
        if config.model:
            # A moving camera also uses weak detections, to keep hold of an object.
            detector = YoloxDetector(config.model, min_score=0.1 if mobile else 0.35,
                                     runtime=config.detector_runtime)
        reference = (
            VisibilityReference.load(config.visibility_reference)
            if config.visibility_reference else None
        )
        self._detector_version = detector.version if detector else None
        self._reader = CameraReader(source, CameraConfig(sample_fps=config.sample_fps))
        self._publisher = Publisher(
            transport, self.heartbeat, queue=EventQueue(config.queue_file))
        self._view = ReplayView(
            view, config.node_id, config.label, str(source), config.simulated,
            live=live_view) if view else None
        if self._view:
            self._view.lane = config.lane_polygon
        self._health = HealthReporter({
            "node_id": config.node_id, "camera_id": config.camera_id,
            "latitude": config.latitude, "longitude": config.longitude,
            "simulated": config.simulated}, self._publish)
        if mobile:
            if location is None and config.location_file:
                location = LocationFile(config.location_file)
            self._pipeline = MobilePipeline(
                config, self._publish, detector, location)
        else:
            self._pipeline = Pipeline(config, self._publish, detector, reference)
        self._sensor = SensorFile(config.sensor_file) if config.sensor_file else None
        self._work, self._machine = Workload(), machine_name()
        self._input = "recorded" if isinstance(source, VideoFileSource) else "live"
        self._process = psutil.Process()
        self._process.cpu_percent()  # the first call only sets the baseline

    def _publish(self, payload) -> None:
        self._publisher.publish(payload)
        if self._view:
            self._view.event(payload)

    def heartbeat(self) -> dict:
        health = self._reader.health()
        visibility = self._pipeline.visibility
        median, p95 = self._pipeline.latency_ms()
        light = self._sensor.read_light() if self._sensor else None
        warmth, now = chip_temperature(), time.monotonic()
        return {
            "schema_version": "2.0",
            "node_id": self._cfg.node_id,
            "mode": self._cfg.mode,
            "camera_id": self._cfg.camera_id,
            "simulated": self._cfg.simulated,
            "input": self._input,
            "machine": self._machine,
            "label": self._cfg.label,
            "latitude": self._cfg.latitude,
            "longitude": self._cfg.longitude,
            "software_version": VERSION,
            "detector_version": self._detector_version,
            "sent_at": datetime.now(timezone.utc).isoformat(),
            "camera_state": health.state.value,
            "camera_reasons": list(health.reasons),
            "last_frame_age_s": health.last_frame_age_s,
            "received_fps": health.received_fps,
            "analysed_fps": self._work.rate(now),
            "skipped_frames": self._reader.dropped_frames,
            "result_delay_ms": self._work.delay_ms(now),
            "objects": self._objects(),
            "camera_reconnects": health.reconnects,
            "location_state": getattr(self._pipeline, "location_state", None),
            "processing_ms_median": median,
            "processing_ms_p95": p95,
            "process_cpu_percent": self._process.cpu_percent(),
            "process_memory_mb": round(self._process.memory_info().rss / 1e6, 1),
            "visibility_class": visibility.visibility.value,
            "visibility_trend": visibility.trend.value,
            "visibility_score": visibility.score,
            "visibility_reason": visibility.reason,
            "pending_events": self._publisher.pending,
            "publish_failures": self._publisher.failures,
            "rejected_events": self._publisher.rejected,
            "discarded_events": self._publisher.discarded,
            "sensor": self._sensor.read() if self._sensor else None,
            # Left out when there is none, so that an older backend still accepts it.
            **({"light_sensor": light} if light else {}),
            **({"chip_temperature_c": warmth} if warmth is not None else {}),
        }

    def _objects(self) -> dict:
        """What the latest picture shows, counted by kind. Most of it is no hazard."""
        if hasattr(self._pipeline, "sightings"):
            labels = [track.label for track, _ in self._pipeline.sightings]
        else:
            labels = [item.label for item in self._pipeline.obstructions]
        return dict(Counter(labels))

    def _report_health(self, health) -> None:
        now = datetime.now(timezone.utc)
        self._health.update("camera", camera_fault(health.state), now)
        location = getattr(self._pipeline, "location_state", None)  # moving cameras only
        if location not in (None, "UNKNOWN"):
            self._health.update("location", location_fault(location), now)
        offline = self._publisher.reachable is False
        self._health.update("network", "BACKEND_UNREACHABLE" if offline else None, now)
        self._health.update("queue", self._publisher.queue_problem, now)

    def run(self) -> None:
        """Run until the source ends or Ctrl+C."""
        self._reader.start()
        self._publisher.start()
        try:
            while True:
                frame = self._reader.get_frame(timeout=0.5)
                health = self._reader.health()
                self._report_health(health)
                if frame is not None:
                    self._pipeline.process(frame, health)
                    done = time.monotonic()
                    self._work.finished(done, frame.timestamp)
                    if self._view:
                        self._view.show(frame, health, self._pipeline, done,
                                        self._reader.dropped_frames)
                elif not self._reader.running:
                    return
                else:
                    self._pipeline.idle(health)
        except KeyboardInterrupt:
            log.info("stopping")
        finally:
            self._reader.stop()
            self._publisher.stop()
            if self._view:
                self._view.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--file", help="recorded clip to play in real time")
    parser.add_argument("--location", help="recorded fixes that belong to --file (mobile only)")
    parser.add_argument("--loop", action="store_true", help="repeat --file until stopped")
    parser.add_argument("--view", help="file for the replay page, with --file")
    parser.add_argument("--live-view", help="file for the live page: the camera's latest picture")
    args = parser.parse_args(argv)
    key, url = os.environ.get("AVYUKT_NODE_KEY"), os.environ.get("AVYUKT_CAMERA_URL")
    logs.configure([key, url])
    if not key:
        parser.error("set AVYUKT_NODE_KEY")
    if not (args.file or url):
        parser.error("pass --file or set AVYUKT_CAMERA_URL")
    try:
        config = NodeConfig.load(args.config)
        source = (
            VideoFileSource(args.file, realtime=True, loop=args.loop)
            if args.file else NetworkStreamSource(url)
        )
        if args.location and not (args.file and config.mode == "mobile"):
            raise ValueError("--location needs --file and a mobile node")
        if args.view and not args.file:
            raise ValueError("--view needs --file")
        if args.live_view and args.file:
            raise ValueError("--live-view is for a live camera, not for --file")
        location = RecordedLocation(args.location) if args.location else None
        node = Node(config, source, HttpTransport(config.backend_url, key), location,
                    args.view or args.live_view, live_view=bool(args.live_view))
    except (OSError, ValueError, TypeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    node.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
