"""Run recorded road footage through AVYUKT and report what it saw.

    python scripts/validate_footage.py D:\\ride.mp4                      # camera on a moving bike
    python scripts/validate_footage.py D:\\ride.mp4 --mount passenger   # held by a passenger
    python scripts/validate_footage.py D:\\ride.mp4 --mount motorcycle \\
        --profile config/motorcycle_profile.yaml --telemetry ride.jsonl
    python scripts/validate_footage.py D:\\road.mp4 --camera fixed       # camera that stands still
    python scripts/validate_footage.py D:\\ride.mp4 --labels labels.csv  # compare with the truth

This is an offline replay on this computer with the program's normal settings. The
originals are only read. Reports go to reports/, annotated videos and frame logs to
clips/footage/, which Git ignores because footage can show people and number plates.
docs/FOOTAGE_VALIDATION.md explains the labels and the results.
"""

import argparse
import csv
import hashlib
import json
import math
import shutil
import sys
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "edge"), str(ROOT / "scripts")]
from avyukt_edge.camera import (  # noqa: E402
    CameraConfig, SourceDisconnected, SourceEnded, VideoFileSource, replay)
from avyukt_edge.detection import YoloxDetector  # noqa: E402
from avyukt_edge.location import RecordedLocation  # noqa: E402
from avyukt_edge.mobile import MobilePipeline  # noqa: E402
from avyukt_edge.node import NodeConfig, Pipeline  # noqa: E402
from avyukt_edge.profile import ProfileError, load  # noqa: E402
from avyukt_edge.telemetry import Telemetry  # noqa: E402
from avyukt_edge.visibility import VisibilityReference  # noqa: E402
from scan_video import scan  # noqa: E402

SCENARIOS = ("normal_daytime", "heavy_traffic", "parked_vehicles", "stationary_obstruction",
             "shadows", "sun_or_glare", "low_light", "motion_blur", "reduced_visibility")
MOUNTS = {
    "not_stated": "Nobody stated how the camera was held.",
    "passenger": "The phone was held by a passenger. This is an early visual check. It says "
                 "nothing about the camera on the motorcycle: height, direction and vibration "
                 "are different.",
    "motorcycle": "The phone was fixed to the motorcycle.",
    "stand": "The camera stood still.",
    "drawn": "SIMULATED: the pictures are drawn.",
}
CLASSES = ("CLEAR", "REDUCED", "SEVERE", "UNKNOWN")
REPORTS = ("raw_footage_validation.md", "raw_footage_metrics.json", "event_timeline.csv")
# Two events of one kind and label this close together are worth a look by a person.
CLOSE_S = 10.0
# An event may come shortly after the bike has passed the vehicle.
LATE_S = 2.0
# Without speed for this share of a moving video, nothing is said about stopped vehicles.
SPEED_SHARE = 0.9
COLUMNS = ("video", "start_s", "end_s", "kind", "value")


def read_labels(path):
    """[(video, start, end, kind, value)]. Raises ValueError with the line number."""
    text = Path(path).read_text(encoding="utf-8-sig")
    first = text.partition("\n")[0].strip().lower()
    comma = ";" if ";" in first else ","  # Excel uses ; where the decimal sign is a comma
    if missing := [c for c in COLUMNS if c not in [x.strip(' "') for x in first.split(comma)]]:
        raise ValueError(f"labels, line 1: no column {', '.join(missing)}")
    rows = []
    reader = csv.DictReader(text.splitlines(), delimiter=comma)
    reader.fieldnames = [name.strip().lower() for name in reader.fieldnames]
    for row in reader:
        try:
            video, start, end, kind, value = (row[c].strip() for c in COLUMNS)
            if not any((video, start, end, kind, value)):
                continue
            start, end = (float(x.replace(",", ".")) for x in (start, end))
            kind = kind.lower()
            value = value.upper() if kind == "visibility" else value.lower()
            allowed = {"visibility": value in CLASSES[:3], "stationary": bool(value),
                       "scenario": value in SCENARIOS}
            if not video or not 0 <= start < end < math.inf or not allowed.get(kind):
                raise ValueError
        except (TypeError, ValueError, AttributeError):
            raise ValueError(f"labels, line {reader.line_num}: not understood") from None
        for v, s, e, k, old in rows:
            if (v, k) != (video, kind):
                continue
            if (k == "visibility" and old != value and s < end and start < e
                    or k == "stationary" and (old == "none") != (value == "none")):
                raise ValueError(f"labels, line {reader.line_num}: contradicts another line")
        rows.append((video, start, end, kind, value))
    if not rows:
        raise ValueError("labels: the file has no labels")
    return rows


def find_damage(packets, decoded, doubts):
    """Parts of a video that cannot be trusted, each up to the next intact key frame.

    A picture only stores what changed since the one before, so after a damaged one all
    others are wrong too, often without a complaint.
    """
    if not packets:
        return []
    have = {round(t, 2) for t in decoded}
    missing = [t for t, _ in packets if round(t, 2) not in have]
    # Pictures may be stored in another order than shown, so a complaint may come early.
    highest, early = packets[0][0], 0.0
    for t, _ in packets:
        highest = max(highest, t)
        early = max(early, highest - t)
    last = max(t for t, _ in packets)
    keys = sorted(t for t, key in packets if key and round(t, 2) in have)
    spans = []
    for t, complaint in sorted([*doubts, *((t, "") for t in missing)]):
        end = next((k for k in keys if k > t + early), last)
        if spans and t < spans[-1]["to_s"]:
            spans[-1]["to_s"] = max(end, spans[-1]["to_s"])
        elif not spans or t > spans[-1]["to_s"] or end > spans[-1]["to_s"]:
            spans.append({"from_s": t, "to_s": end, "decoder": ""})
        spans[-1]["decoder"] = spans[-1]["decoder"] or complaint
    for span in spans:
        span["to_end"] = span["to_s"] == last
        span["frames_missing"] = sum(inside(span, t) for t in missing)
    return spans


def inside(span, t):
    return span["from_s"] <= t and (span["to_end"] or t < span["to_s"])


def ratio(part, whole):
    return round(part / whole, 3) if whole else None


def score_obstructions(truth, events, labelled):
    """truth: (video, start, end, label); events: (video, time); labelled: checked videos."""
    found, duplicates, false = set(), 0, 0
    for video, t in events:
        if video not in labelled:
            continue
        fits = [i for i, (v, start, end, _) in enumerate(truth)
                if v == video and start <= t <= end + LATE_S]
        new = [i for i in fits if i not in found]
        if new:
            found.add(new[0])
        elif fits:
            duplicates += 1
        else:
            false += 1
    return {"labelled": len(truth), "found": len(found), "missed": len(truth) - len(found),
            "false": false, "duplicates": duplicates,
            "precision": ratio(len(found), len(found) + false),
            "recall": ratio(len(found), len(truth))}


def score_visibility(pairs):
    """pairs: (label, output) of each labelled frame."""
    table = Counter(pairs)
    return {"frames": len(pairs),
            "table": {label: {c: table[label, c] for c in CLASSES} for label in CLASSES[:3]},
            "false_severe": sum(n for (want, got), n in table.items()
                                if got == "SEVERE" and want != "SEVERE"),
            "missed_severe": sum(n for (want, got), n in table.items()
                                 if want == "SEVERE" and got != "SEVERE")}


class Recorder:
    """Passes detections on and remembers the latest ones for the log."""

    def __init__(self, detector):
        self._detector, self.version, self.latest = detector, detector.version, []

    def detect(self, image):
        self.latest = self._detector.detect(image)
        return self.latest


def build(args, detector, publish):
    if args.camera == "fixed":
        config = NodeConfig(node_id="REPLAY", latitude=0.0, longitude=0.0,
                            backend_url="http://unused", sample_fps=args.fps)
        reference = VisibilityReference.load(args.reference) if args.reference else None
        return Pipeline(config, publish, detector, reference)
    config = NodeConfig(
        node_id="REPLAY", latitude=None, longitude=None, backend_url="http://unused",
        mode="mobile", sample_fps=args.fps,
        camera=args.geometry, camera_measured=args.camera_measured)
    location = None
    if args.telemetry:
        location = Telemetry(args.telemetry, args.video_starts_at)
    elif args.location:
        location = RecordedLocation(args.location)
    return MobilePipeline(config, publish, detector, location)


def seen_objects(pipeline):
    """What was decided about each object: the same shape for both kinds of camera."""
    if isinstance(pipeline, MobilePipeline):
        return [{"id": t.id, "label": t.label, "box": t.box, "motion": s.motion.value,
                 "reason": s.reason, "range_m": s.range_m and round(s.range_m, 1),
                 "in_path": s.in_path, "decision": pipeline.decision(t, s)}
                for t, s in pipeline.sightings]
    return [{"id": o.key[:8], "label": o.label, "box": o.box, "motion": o.stage.value,
             "reason": " ".join(o.reasons), "stationary_s": round(o.stationary_s, 1),
             "decision": "CONFIRMED_OBSTRUCTION" if o.stage.value == "CONFIRMED"
             else "STATIONARY_CANDIDATE"} for o in pipeline.obstructions]


def no_picture(image, t):
    dark = np.zeros_like(image)
    cv2.putText(dark, f"{t:.1f} s: DAMAGED, NOT ANALYSED", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 200, 255), 1, cv2.LINE_AA)
    return dark


def draw(image, record, objects, detections):
    image = image.copy()

    def text(line, x, y, colour):
        x, y, font = int(x), int(y), cv2.FONT_HERSHEY_SIMPLEX
        (wide, high), below = cv2.getTextSize(line, font, 0.5, 1)
        cv2.rectangle(image, (x - 2, y - high - 1), (x + wide + 2, y + below - 1), (0, 0, 0), -1)
        cv2.putText(image, line, (x, y), font, 0.5, colour, 1)

    for d in detections:
        x1, y1, x2, y2 = map(int, d.box)
        cv2.rectangle(image, (x1, y1), (x2, y2), (200, 200, 200), 1)
        text(f"{d.label} {d.score:.2f}", x1, y1 - 5, (255, 255, 255))
    for o in objects:
        x1, y1, x2, y2 = map(int, o["box"])
        if o["decision"] == "CONFIRMED_OBSTRUCTION":
            cv2.rectangle(image, (x1, y1), (x2, y2), (0, 0, 255), 3)
        elif o["decision"].startswith("STATIONARY"):
            cv2.rectangle(image, (x1, y1), (x2, y2), (0, 200, 255), 2)
        text(f"#{o['id']} {o['decision']}", x1, y2 + 15, (0, 200, 255))
    colour = {"CLEAR": (0, 255, 0), "REDUCED": (0, 200, 255), "SEVERE": (0, 0, 255)}.get(
        record["visibility"], (200, 200, 200))
    text(f"{record['t']:.1f}s  visibility {record['visibility']} {record['visibility_reason']}",
         8, 18, colour)
    text(f"camera {record['camera']} {' '.join(record['camera_reasons'])}", 8, 36, (255, 255, 255))
    for i, event in enumerate(record["events"]):
        text(f"EVENT {event}", 8, 56 + 18 * i, (0, 0, 255))
    text("Program output, not checked by a person", 8, image.shape[0] - 8, (255, 255, 255))
    return image


def checksum(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def spread(values):
    if not values:
        return None
    low, middle, high = np.percentile(values, (5, 50, 95))
    return {"count": len(values), "p5": round(float(low), 3), "median": round(float(middle), 3),
            "p95": round(float(high), 3), "mean": round(float(np.mean(values)), 3)}


class FootageSource(VideoFileSource):
    """Goes on after damage, and hands over nothing that is damaged."""

    def __init__(self, path, damage, tries):
        super().__init__(path)
        self.damage, self.tries, self.frames = damage, tries, 0

    def read(self):
        for left in range(self.tries, -1, -1):
            try:
                image = super().read()
                break
            except SourceEnded:
                if not left:
                    raise
        self.frames += 1
        return None if any(inside(s, self.media_time) for s in self.damage) else image


def process(path, args, detector):
    """(summary, frame records, event rows) of one video."""
    summary = {"video": path.name, "status": "MISSING"}
    if not path.is_file():
        return summary, [], []
    before = checksum(path)
    summary |= {"status": "UNREADABLE", "sha256": before}
    cap = cv2.VideoCapture(str(path))
    expected = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) if cap.isOpened() else 0
    summary["rotation_deg"] = int(cap.get(cv2.CAP_PROP_ORIENTATION_META)) if expected else None
    summary["nominal_fps"] = round(cap.get(cv2.CAP_PROP_FPS), 2) if expected else None
    cap.release()
    if expected:
        print("  looking for damage ...", flush=True)
        found = scan(path)
        summary["damage"] = None if found is None else find_damage(*found)
    damage = summary.get("damage") or []

    sent, rows, records, latencies, scores = [], [], [], [], {}
    shakes, rolls = [], []
    known = set()
    pipeline = build(args, detector, sent.append)
    start = datetime(2000, 1, 1, tzinfo=timezone.utc)  # only differences matter
    me = psutil.Process()
    cpu, wall, memory = me.cpu_times(), time.perf_counter(), 0
    writer, source, written = None, FootageSource(path, damage, max(expected, 300)), 0
    speed_known, waiting, image = 0, list(damage), None

    def fill(until):
        """Keeps the annotated video's clock right where pictures are missing."""
        nonlocal written
        while written < round(until * args.fps):
            t = written / args.fps
            writer.write(no_picture(image, t) if any(inside(s, t) for s in damage) else image)
            written += 1

    log = open(args.output / f"{path.stem}-frames.jsonl", "w", encoding="utf-8")
    try:
        for frame, health in replay(source, CameraConfig(sample_fps=args.fps)):
            sent.clear()
            detector.latest = []
            while waiting and waiting[0]["from_s"] <= frame.timestamp:
                log.write(json.dumps({"not_analysed": waiting.pop(0)}) + "\n")
            frame = replace(frame, received_at=start + timedelta(seconds=frame.timestamp))
            began = time.perf_counter()
            pipeline.process(frame, health)
            took = (time.perf_counter() - began) * 1000
            latencies.append(took)
            speed_known += getattr(pipeline, "location_state", None) == "OK"
            if (shake := getattr(pipeline, "shake", None)) and shake.measured:
                shakes.append(abs(shake.offset_px))
                rolls.append(abs(shake.rolled_deg))
            detections = [d for d in detector.latest if d.score >= args.min_score]
            objects = seen_objects(pipeline)
            result = pipeline.visibility
            for d in detections:
                scores.setdefault(d.label, []).append(d.score)
            new_rows = []
            for event in sent:
                new_rows.append({
                    "video": path.name, "time_s": round(frame.timestamp, 2),
                    "event_id": event["event_id"], "event_type": event["event_type"],
                    "state": event["validation_state"],
                    "what": event.get("object_label") or event.get("visibility_class") or "",
                    "confidence": event["confidence"], "update": event["event_id"] in known})
                known.add(event["event_id"])
            rows += new_rows
            record = {
                "t": round(frame.timestamp, 3), "camera": health.state.value,
                "camera_reasons": list(health.reasons), "brightness": health.brightness,
                "sharpness": health.sharpness, "visibility": result.visibility.value,
                "visibility_reason": result.reason, "visibility_score": result.score,
                "detections": [{"label": d.label, "score": round(d.score, 3),
                                "box": [round(v) for v in d.box]} for d in detections],
                "objects": [o | {"box": [round(float(v)) for v in o["box"]]} for o in objects],
                "events": [f"{r['event_type']} {r['what']} {r['state']}" for r in new_rows],
                "ms": round(took, 1)}
            log.write(json.dumps(record) + "\n")
            records.append(record)
            if writer is None:
                size = (frame.image.shape[1], frame.image.shape[0])
                writer = cv2.VideoWriter(
                    str(args.output / f"{path.stem}-annotated.mp4"),
                    cv2.VideoWriter_fourcc(*"mp4v"), args.fps, size)
                summary["size"] = list(size)
                summary["annotated"] = writer.isOpened()
            picture = draw(frame.image, record, objects, detections)
            image = picture if image is None else image
            fill(frame.timestamp)
            image = picture
            writer.write(image)
            written += 1
            if len(records) % 25 == 0:
                memory = max(memory, me.memory_info().rss)
    except SourceDisconnected:
        pass  # the summary says how much was read
    finally:
        for span in waiting:
            log.write(json.dumps({"not_analysed": span}) + "\n")
        log.close()
        if writer is not None and damage and damage[-1]["to_end"]:
            fill(damage[-1]["to_s"])
        if writer is not None:
            writer.release()
    if not records:
        return summary, [], []
    wall, used = time.perf_counter() - wall, me.cpu_times()
    memory = max(memory, me.memory_info().rss)
    firsts = [r for r in rows if not r["update"]]
    close = sum(any(a["event_type"] == b["event_type"] and a["what"] == b["what"]
                    and 0 <= b["time_s"] - a["time_s"] <= CLOSE_S for a in firsts[:i])
                for i, b in enumerate(firsts))
    return summary | {
        "status": "PROCESSED" if source.frames >= 0.98 * expected and not damage
        else "INCOMPLETE",
        "original_unchanged": checksum(path) == before,
        "frames_in_file": expected, "frames_read": source.frames,
        "frames_analysed": len(records), "duration_s": records[-1]["t"],
        "camera_states": dict(Counter(r["camera"] for r in records)),
        "camera_reasons": dict(Counter(x for r in records for x in r["camera_reasons"])),
        "visibility": dict(Counter(r["visibility"] for r in records)),
        "visibility_unknown_reasons": dict(Counter(
            r["visibility_reason"] for r in records if r["visibility"] == "UNKNOWN")),
        "detections": {k: spread(v) for k, v in sorted(scores.items())},
        "motion_reasons": dict(Counter(o["reason"] for r in records for o in r["objects"]
                                       if o["reason"])),
        "decisions": dict(Counter(o["decision"] for r in records for o in r["objects"])),
        "camera_motion": None if args.camera == "fixed" else {
            "measured_share": round(len(shakes) / len(records), 2),
            "horizon_shift_px": spread(shakes), "roll_between_frames_deg": spread(rolls),
            "sharpness": spread([r["sharpness"] for r in records if r["sharpness"] is not None])},
        "speed_known_share": None if args.camera == "fixed" else round(
            speed_known / len(records), 3),
        "telemetry": Telemetry(args.telemetry).summary() if args.telemetry else None,
        "events": dict(Counter(r["event_type"] for r in firsts)),
        "event_updates": len(rows) - len(firsts), "possible_duplicates": close,
        "processing_ms": spread(latencies),
        "processing_fps": round(1000 * len(latencies) / sum(latencies), 1),
        "whole_run_fps": round(len(records) / wall, 1),
        "cpu_percent_of_one_core": round(
            100 * (used.user + used.system - cpu.user - cpu.system) / wall),
        "memory_peak_mb": round(memory / 1e6),
    }, records, rows


def compare(labels, records, rows, judged):
    """(ground truth results, results of each scenario). judged: videos with known speed."""
    def within(name, start, end):
        return [r for r in records.get(name, []) if start <= r["t"] <= end]

    scenarios = {}
    for scenario in SCENARIOS:
        parts = [r for r in labels if r[3] == "scenario" and r[4] == scenario]
        chosen = [f for name, start, end, *_ in parts for f in within(name, start, end)]
        scenarios[scenario] = "NOT TESTED" if not chosen else {
            "frames": len(chosen),
            "visibility": dict(Counter(f["visibility"] for f in chosen)),
            "camera_not_online": sum(f["camera"] != "ONLINE" for f in chosen),
            "detections_per_frame": round(sum(len(f["detections"]) for f in chosen)
                                          / len(chosen), 2),
            "events": sum(not r["update"] and any(
                r["video"] == name and start <= r["time_s"] <= end + LATE_S
                for name, start, end, *_ in parts) for r in rows)}
    truth = {}
    pairs = [(value, f["visibility"]) for name, start, end, kind, value in labels
             if kind == "visibility" for f in within(name, start, end)]
    if pairs:
        truth["visibility"] = score_visibility(pairs)
    marked = [r for r in labels if r[3] == "stationary" and r[0] in judged]
    if marked:
        truth["obstructions"] = score_obstructions(
            [(v, s, e, value) for v, s, e, _, value in marked if value != "none"],
            [(r["video"], r["time_s"]) for r in rows
             if r["event_type"] == "stationary_obstruction" and not r["update"]],
            {r[0] for r in marked})
    return truth or None, scenarios


def problems(args, summaries, labels, records):
    """(what was seen, what to do). Only things that follow from the numbers."""
    found = []
    names = {v["video"] for v in summaries}
    for name in sorted({r[0] for r in labels} - names):
        found.append((f"{name}: labelled, but not in this run",
                      "Write the name exactly like the file, with capital letters and ending"))
    for name, start, end, kind, _ in labels:
        if records.get(name) and not any(start <= r["t"] <= end for r in records[name]):
            found.append((f"{name}: the label {kind}, {start:g} to {end:g} s, fits no analysed "
                          "picture", "Check its times"))
    for v in summaries:
        name = v["video"]
        if "frames_analysed" not in v:
            found.append((f"{name}: {v['status'].lower()}, nothing was analysed",
                          "Copy the file again, or export it as MP4 (H.264)"))
            continue
        if v["damage"] is None:
            found.append((f"{name}: the check for damage did not work",
                          "Damaged pictures may be among the results"))
        if v["damage"]:
            found.append((f"{name}: {len(v['damage'])} damaged parts, not analysed",
                          "Copy the file again. If that does not help, the recording is damaged"))
        known = v["frames_read"] + sum(s["frames_missing"] for s in v["damage"] or [])
        if known < 0.98 * v["frames_in_file"]:
            found.append((f"{name}: {v['frames_in_file'] - known} more frames are missing, at "
                          "times the file no longer tells", "Copy the file again"))
        if not v["annotated"]:
            found.append((f"{name}: the annotated video could not be written",
                          "Check the free space and the folder of --output"))
        if (args.telemetry or args.location) and v["speed_known_share"] < SPEED_SHARE:
            found.append((f"{name}: speed is known for {v['speed_known_share']:.0%} of the "
                          "analysed pictures", "Check --video-starts-at and whether the "
                          "recording covers the video"))
        if not v["original_unchanged"]:
            found.append((f"{name}: the file changed during the run", "Run again"))
        width, height = v["size"]
        if height > width and args.camera == "moving":
            found.append((f"{name}: upright picture", "Film sideways. In an upright picture the "
                          "angle of view and the horizon differ, so distances are wrong"))
        missing = v["motion_reasons"].get("NO_SPEED", 0)
        if missing:
            found.append((f"{name}: {missing} sightings could not be judged without speed, so no "
                          "stopped vehicle can be reported", "Record the position with the video "
                          "and pass --telemetry, or use --camera fixed if the camera stood still"))
        unknown = v["visibility"].get("UNKNOWN", 0)
        if unknown > 0.2 * v["frames_analysed"]:
            found.append((f"{name}: visibility UNKNOWN in {unknown} of {v['frames_analysed']} "
                          f"frames ({show(v['visibility_unknown_reasons'])})",
                          "Look at these frames in the annotated video"))
        if v["possible_duplicates"]:
            found.append((f"{name}: {v['possible_duplicates']} events follow a similar one "
                          f"within {CLOSE_S:.0f} s", "Check whether it is the same object"))
        if v["processing_ms"]["p95"] > 1000 / args.fps:
            found.append((f"{name}: P95 of {v['processing_ms']['p95']:.0f} ms is too slow for "
                          f"{args.fps:g} pictures a second", "Lower the rate"))
    return found


def describe(motion):
    if not motion or not motion["horizon_shift_px"]:
        return "not measured"
    return (f"measured in {motion['measured_share']:.0%} of frames; horizon shift P95 "
            f"{motion['horizon_shift_px']['p95']:.1f} px, roll between frames P95 "
            f"{motion['roll_between_frames_deg']['p95']:.1f}°")


def describe_damage(spans):
    if spans is None:
        return "check did not work"
    return "<br>".join(
        f"{s['from_s']:.2f} to {s['to_s']:.2f} s not analysed, {s['frames_missing']} frames "
        f"missing{', decoder: ' + s['decoder'].replace('|', '/') if s['decoder'] else ''}"
        for s in spans) or "no damage found"


def show(counts):
    return ", ".join(f"{k} {v}" for k, v in counts.items()) or "none"


def write_report(path, args, metrics, found):
    lines = [
        "# Raw footage validation", "",
        f"- **Kind of test:** offline replay on a laptop, {metrics['created']}. This is not a "
        "test of the UNO Q, the phone's stream or a ride.",
        f"- **Camera:** {args.camera}. **Pictures a second:** {args.fps:g}. **Detector:** "
        f"{metrics['detector']}, smallest score counted {args.min_score}. Normal settings, "
        "nothing was tuned to this footage.", f"- **Mounting:** {MOUNTS[args.mount]}"]
    if args.camera == "moving":
        place = ", ".join(f"{k} {v:g}" for k, v in args.geometry.items())
        lines.append(f"- **Camera place, {'measured' if args.camera_measured else 'ASSUMED'}:** "
                     f"{place}. Speed: "
                     f"{'recorded' if metrics['speed_available'] else 'not available'}.")
        if not args.camera_measured:
            lines.append("- Because the place was not measured, distances are doubtful and every "
                         "hazard stays a *candidate*.")
        if args.open_points:
            lines.append(f"- Open in the profile: {'; '.join(args.open_points)}.")
    lines += ["- Everything below is **program output** unless it says *label*.", "", "## Videos"]
    for v in metrics["videos"]:
        lines += ["", f"### {v['video']}: {v['status']}", ""]
        if "frames_analysed" not in v:
            continue
        ms, speed = v["processing_ms"], v["speed_known_share"]
        lines += [
            "| | |", "|---|---|",
            f"| Length, picture | {v['duration_s']:.1f} s, {v['size'][0]}×{v['size'][1]}, "
            f"rotation mark {v['rotation_deg']}° |",
            f"| Frames read, analysed | {v['frames_read']} of {v['frames_in_file']}, "
            f"{v['frames_analysed']} |",
            f"| Damage | {describe_damage(v['damage'])} |",
            f"| Camera health | {show(v['camera_states'])} |",
            f"| Visibility | {show(v['visibility'])} |",
            f"| Events | {show(v['events'])}; {v['event_updates']} updates, "
            f"{v['possible_duplicates']} possible duplicates |",
            f"| Decisions, once per object and frame | {show(v['decisions'])} |",
            f"| Reasons | {show(v['motion_reasons'])} |",
            f"| Camera movement | {describe(v['camera_motion'])} |",
            f"| Speed known | {'not needed' if speed is None else format(speed, '.0%')} |",
            f"| Telemetry | {show(v['telemetry']['counts']) if v['telemetry'] else 'none'} |",
            f"| Processing | {ms['mean']:.1f} ms mean, {ms['median']:.1f} median, "
            f"{ms['p95']:.1f} P95; {v['processing_fps']} pictures a second |",
            f"| CPU, memory | {v['cpu_percent_of_one_core']} % of one core, "
            f"{v['memory_peak_mb']} MB, including decoding and drawing |"]
        if v["detections"]:
            lines += ["", "| Detected | Count | Score P5 | Median | P95 |", "|---|---|---|---|---|"]
            lines += [f"| {k} | {d['count']} | {d['p5']} | {d['median']} | {d['p95']} |"
                      for k, d in v["detections"].items()]
    lines += ["", "## Compared with labels", ""]
    truth = metrics["ground_truth"]
    if not truth:
        lines.append("**Accuracy was not measured**, because there are no labels made by a person. "
                     "False alarms and missed hazards are unknown.")
    if metrics["stopped_vehicles_not_measured"]:
        lines.append("- **Stopped vehicles: NOT MEASURED** in "
                     f"{', '.join(metrics['stopped_vehicles_not_measured'])}. There are labels, "
                     "but the camera moved and its speed is not known well enough to judge.")
    if truth and "obstructions" in truth:
        t = truth["obstructions"]
        lines.append(f"- **Stopped vehicles:** {t['found']} of {t['labelled']} labelled ones "
                     f"found, {t['missed']} missed, {t['false']} false, {t['duplicates']} reported "
                     f"twice. Precision {t['precision']}, recall {t['recall']}.")
    if truth and "visibility" in truth:
        t = truth["visibility"]
        lines += [f"- **Visibility:** {t['frames']} labelled frames, {t['false_severe']} wrongly "
                  f"SEVERE, {t['missed_severe']} SEVERE ones missed.", "",
                  "| Label | " + " | ".join(CLASSES) + " |", "|---|" + "---|" * len(CLASSES)]
        lines += [f"| {label} | " + " | ".join(str(row[c]) for c in CLASSES) + " |"
                  for label, row in t["table"].items()]
        lines += ["", "Neighbouring frames look alike, so they do not count as separate tests."]
    lines += ["", "## Scenarios", "", "NOT TESTED means that no label names this scenario.", "",
              "| Scenario | Frames | Visibility | Detections per frame | Events |",
              "|---|---|---|---|---|"]
    for name, s in metrics["scenarios"].items():
        title = name.replace("_", " ")
        lines.append(f"| {title} | NOT TESTED | | | |" if s == "NOT TESTED" else
                     f"| {title} | {s['frames']} | {show(s['visibility'])} | "
                     f"{s['detections_per_frame']} | {s['events']} |")
    lines += ["", "## Problems and what to do", ""]
    lines += [f"- {what}. *{do}.*" for what, do in found] or ["- None that the program can see."]
    lines += ["", "## Not covered by the program", "",
              "- Rocks, fallen trees, potholes and other debris: the detector does not know them.",
              "- Visibility in metres.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def moment(text):
    """Seconds, or the UTC seconds of a date and time."""
    try:
        value = float(text)
    except ValueError:
        value = datetime.fromisoformat(text)
        if value.tzinfo is None:
            raise ValueError("needs a time zone") from None
        value = value.timestamp()
    if not math.isfinite(value):
        raise ValueError
    return value


def main(argv=None, detector=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--camera", choices=("moving", "fixed"), default="moving")
    parser.add_argument("--fps", type=float, default=5, help="pictures analysed a second")
    parser.add_argument("--mount", choices=MOUNTS, default="not_stated",
                        help="how the phone was held")
    parser.add_argument("--profile", type=Path, help="motorcycle profile, for --mount motorcycle")
    parser.add_argument("--telemetry", type=Path, help="the phone's sensors, one moving video")
    parser.add_argument("--video-starts-at", type=moment,
                        help='telemetry time at the first frame: seconds, or a date and time '
                             'with zone such as 2027-01-10T11:00:01+05:30')
    parser.add_argument("--location", type=Path, help="positions only, one moving video")
    parser.add_argument("--reference", type=Path, help="clear-weather reference, fixed camera")
    parser.add_argument("--labels", type=Path, help="CSV made by a person")
    parser.add_argument("--hfov", type=float, default=65)
    parser.add_argument("--height", type=float, default=1.2)
    parser.add_argument("--horizon", type=float, default=0.42)
    parser.add_argument("--reports", type=Path, default=ROOT / "reports")
    parser.add_argument("--output", type=Path, default=ROOT / "clips" / "footage")
    args = parser.parse_args(argv)
    args.min_score = 0.35  # weaker detections only help to follow an object
    if args.location and args.telemetry:
        parser.error("use --telemetry or --location, not both")
    if (args.location or args.telemetry) and (len(args.videos) != 1 or args.camera == "fixed"):
        parser.error("--telemetry and --location belong to one video of a moving camera")
    if bool(args.telemetry) != (args.video_starts_at is not None):
        parser.error("--telemetry and --video-starts-at belong together: without the start, "
                     "speeds would be matched to the wrong pictures")
    if (args.mount == "motorcycle") != bool(args.profile):
        parser.error("--mount motorcycle and --profile belong together")
    if args.camera == "fixed" and args.mount not in ("not_stated", "stand", "drawn"):
        parser.error("a camera on a motorcycle or with a passenger is not fixed")
    args.geometry = {"hfov_deg": args.hfov, "height_m": args.height, "horizon": args.horizon}
    args.camera_measured, args.open_points = False, []
    if args.mount == "drawn":
        args.camera_measured = True  # the drawing's own values are exact
    if args.profile:
        try:
            measured, args.camera_measured, args.open_points = load(args.profile).camera()
        except (OSError, ProfileError) as error:
            parser.error(f"profile: {error}")
        args.geometry |= measured
        # Kept apart, so that nobody takes a passenger's video for a test of the real mount.
        args.reports, args.output = (p / "motorcycle_mounted" for p in (args.reports, args.output))
    if args.reference and args.camera == "moving":
        parser.error("--reference is for a fixed camera")
    if not 0 < args.fps <= 30:
        parser.error("--fps must be above 0 and at most 30")
    if len({v.stem.lower() for v in args.videos}) != len(args.videos):
        parser.error("two videos have the same name, so their results would mix")
    if any(v.resolve().parent == args.output.resolve() for v in args.videos):
        parser.error("--output must not be the folder of the footage")
    try:
        labels = read_labels(args.labels) if args.labels else []
        build(args, None, print)  # so that wrong values stop it before anything is moved
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    detector = Recorder(detector or YoloxDetector(
        ROOT / "models" / "yolox_nano.onnx", min_score=0.1 if args.camera == "moving" else 0.35))
    args.reports.mkdir(parents=True, exist_ok=True)
    args.output.mkdir(parents=True, exist_ok=True)
    now = datetime.now().astimezone()
    old = [args.reports / name for name in REPORTS if (args.reports / name).exists()]
    if old:
        kept = args.reports / f"earlier-{now:%Y%m%d-%H%M%S-%f}"
        kept.mkdir()
        for file in old:
            shutil.move(file, kept / file.name)

    summaries, records, rows = [], {}, []
    for path in args.videos:
        print(f"{path.name} ...", flush=True)
        summary, records[path.name], new = process(path, args, detector)
        summaries.append(summary)
        rows += new
        print(f"  {summary['status']}, {summary.get('frames_analysed', 0)} frames analysed")
    judged = {v["video"] for v in summaries if "frames_analysed" in v and (
        args.camera == "fixed" or v["speed_known_share"] >= SPEED_SHARE)}
    unjudged = {r[0] for r in labels if r[3] == "stationary" and records.get(r[0])}
    truth, scenarios = compare(labels, records, rows, judged)
    found = problems(args, summaries, labels, records)
    metrics = {"kind": "offline replay", "created": now.isoformat(timespec="seconds"),
               "camera": args.camera, "sample_fps": args.fps, "detector": detector.version,
               "speed_available": any(v.get("speed_known_share") for v in summaries),
               "mount": args.mount, "camera_place": args.geometry,
               "camera_measured": args.camera_measured, "videos": summaries,
               "ground_truth": truth,
               "stopped_vehicles_not_measured": sorted(unjudged - judged), "scenarios": scenarios,
               "problems": [{"seen": a, "do": b} for a, b in found]}
    (args.reports / REPORTS[1]).write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    with open(args.reports / REPORTS[2], "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ["video", "time_s", "event_id", "event_type", "state",
                                       "what", "confidence", "update"])
        writer.writeheader()
        writer.writerows(rows)
    write_report(args.reports / REPORTS[0], args, metrics, found)
    print("Report:", args.reports / REPORTS[0])
    print("Annotated video and frame logs:", args.output)
    return 0 if all(s["status"] == "PROCESSED" for s in summaries) else 1


if __name__ == "__main__":
    sys.exit(main())
