"""Shows a recorded video with what the program made of it, for the replay page.

One file, replaced for every analysed picture, so picture, boxes and numbers always
belong together. A live camera's pictures are written only with --live-view, one at a
time, and the last one is deleted at the end.
"""

import base64
import json
import os
import time
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
import psutil

from .obstruction import iou
from .tracking import START_SCORE

HAZARDS = ("stationary_obstruction", "visibility_degradation")


def _object(item, score, decision, reason, label=None) -> dict:
    return {"box": [round(float(v)) for v in item.box], "label": label or item.label,
            "score": round(float(score), 2), "decision": decision, "reason": reason}


class ReplayView:
    def __init__(self, path, node_id, label, video, simulated, live=False):
        self.path, self._live = Path(path), live
        self._fixed = {"node_id": node_id, "label": label, "input": "live" if live else "recorded",
                       "video": "live camera" if live else video, "simulated": simulated,
                       "started_at": datetime.now(timezone.utc).isoformat()}
        self.lane = None  # fixed cameras: the marked lane, in 0-1 image coordinates
        self._process = psutil.Process()
        self._connection, self._pass, self._skipped = None, 0, 0
        self._latest = {}
        self._restart(0)

    def _restart(self, skipped):
        """Totals are for one pass of the video."""
        self._before = skipped
        self._counts = {name: Counter() for name in (
            "detected", "decisions", "reasons", "visibility", "visibility_reasons", "camera")}
        self._delays, self._first, self._last = deque(maxlen=3000), None, None
        self._analysed = 0
        self._events = Counter()
        self._recent = deque(maxlen=10)  # for a page that asks less often than we answer
        self._cpu, self._memory = self._process.cpu_times(), 0.0
        self._started = time.monotonic()

    def event(self, payload) -> None:
        """Every event that the program sends to the backend, also a renewed one."""
        kind = payload["event_type"]
        self._events["sent"] += 1
        self._events[payload["validation_state"] if kind in HAZARDS else "fault"] += 1

    def show(self, frame, health, pipeline, now, skipped) -> None:
        if frame.connection_id != self._connection:
            self._connection = frame.connection_id
            self._pass += 1
            self._restart(skipped)
        self._skipped, count = skipped, self._counts
        self._first = frame.timestamp if self._first is None else self._first
        self._last = now
        self._analysed += 1
        self._delays.append((now - frame.timestamp) * 1000)
        self._memory = max(self._memory, self._process.memory_info().rss / 1e6)
        moving = hasattr(pipeline, "sightings")
        objects = self._followed(frame, pipeline) if moving else self._stopped(pipeline)
        for item in objects:
            count["decisions"][item["decision"]] += 1
            count["reasons"][item["reason"].partition(" ")[0]] += 1
        seen = pipeline.visibility
        count["visibility"][seen.visibility.value] += 1
        count["visibility_reasons"][seen.reason.partition("=")[0] or "NONE"] += 1
        count["camera"][health.state.value] += 1
        height, width = frame.image.shape[:2]
        _, picture = cv2.imencode(".jpg", frame.image, [cv2.IMWRITE_JPEG_QUALITY, 80])
        result = {"frame": frame.number, "video_time_s": frame.media_time, "objects": objects,
                  "camera_state": health.state.value, "camera_reasons": list(health.reasons),
                  "visibility": {"class": seen.visibility.value, "reason": seen.reason,
                                 "score": seen.score, "trend": seen.trend.value}}
        self._recent.append(result)
        self._latest = self._fixed | result | {
            "pass": self._pass, "width": width, "height": height,
            "location_state": pipeline.location_state if moving else "FIXED_CAMERA",
            "lane": self.lane, "recent": list(self._recent),
            # How far the video had moved on when this result was ready.
            "behind_s": round(now - frame.timestamp, 3),
            "picture": base64.b64encode(picture).decode()}
        self._write(finished=False)

    def _followed(self, frame, pipeline) -> list:
        """A camera on a motorcycle: everything that is followed."""
        objects = []
        for track, sighting in pipeline.sightings:
            if track.last_seen == frame.timestamp:  # not left from an earlier picture
                objects.append(_object(
                    track, track.score, pipeline.decision(track, sighting), sighting.reason,
                    track.seen_as))
                self._counts["detected"][track.seen_as] += track.score >= START_SCORE
        return objects

    def _stopped(self, pipeline) -> list:
        """A fixed camera: what stands in the lane, then everything else it saw."""
        objects = []
        for item in pipeline.obstructions:
            confirmed = item.stage.value == "CONFIRMED"
            objects.append(_object(
                item, item.confidence,
                "CONFIRMED_OBSTRUCTION" if confirmed else "STATIONARY_CANDIDATE",
                ", ".join(item.reasons) or f"stopped {item.stationary_s:.0f} s"))
        for found in pipeline.detections:
            self._counts["detected"][found.label] += 1
            if all(iou(found.box, item.box) < 0.5 for item in pipeline.obstructions):
                objects.append(_object(found, found.score, "NOT_STOPPED_IN_LANE", "NONE"))
        return objects

    def _totals(self) -> dict:
        cpu = self._process.cpu_times()
        used = cpu.user + cpu.system - self._cpu.user - self._cpu.system
        passed = max(time.monotonic() - self._started, 1e-3)
        mean, p95 = np.mean(self._delays), np.percentile(self._delays, 95)
        return {
            "read": self._latest["frame"], "analysed": self._analysed,
            "skipped": self._skipped - self._before,
            **{name: {k: v for k, v in c.items() if v} for name, c in self._counts.items()},
            "events_sent": self._events["sent"], "candidates": self._events["CANDIDATE"],
            "confirmed": self._events["CONFIRMED"], "faults": self._events["fault"],
            "fps": round(self._analysed / max(self._last - self._first, 1.0), 2),
            "delay_ms_mean": round(float(mean), 1), "delay_ms_p95": round(float(p95), 1),
            "cpu_percent": round(100 * used / passed), "memory_mb_max": round(self._memory, 1)}

    def _write(self, finished):
        text = json.dumps(self._latest | {"finished": finished, "totals": self._totals()})
        spare = self.path.with_suffix(".new")
        try:
            spare.write_text(text, encoding="utf-8")
            os.replace(spare, self.path)
        except OSError:
            return False  # someone is reading it; the next picture replaces it
        return True

    def close(self) -> None:
        if self._live:
            return self._delete()
        for _ in range(20):
            if not self._latest or self._write(finished=True):
                return
            time.sleep(0.05)

    def _delete(self) -> None:
        for file in (self.path, self.path.with_suffix(".new")):
            for _ in range(20):
                try:
                    file.unlink(missing_ok=True)
                    break
                except PermissionError:  # Windows: it is just being read
                    time.sleep(0.05)
