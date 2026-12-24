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
sys.path[:0] = [str(ROOT / "edge")]
from avyukt_edge.camera import (  # noqa: E402
    CameraConfig, SourceDisconnected, VideoFileSource, replay)
from avyukt_edge.detection import YoloxDetector  # noqa: E402
from avyukt_edge.location import RecordedLocation  # noqa: E402
from avyukt_edge.mobile import MobilePipeline  # noqa: E402
from avyukt_edge.node import NodeConfig, Pipeline  # noqa: E402
from avyukt_edge.profile import ProfileError, load  # noqa: E402
from avyukt_edge.telemetry import Telemetry  # noqa: E402
from avyukt_edge.visibility import VisibilityReference  # noqa: E402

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


def read_labels(path):
    """[(video, start, end, kind, value)]. Raises ValueError with the line number."""
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as file:
        for number, row in enumerate(csv.DictReader(file), 2):
            try:
                start, end = float(row["start_s"]), float(row["end_s"])
                kind, value = row["kind"].strip(), row["value"].strip()
                allowed = {"visibility": value in CLASSES[:3], "stationary": bool(value),
                           "scenario": value in SCENARIOS}
                if not 0 <= start < end or not allowed.get(kind):
                    raise ValueError
            except (KeyError, TypeError, ValueError, AttributeError):
                raise ValueError(f"labels, line {number}: not understood") from None
            rows.append((row["video"].strip(), start, end, kind, value))
    return rows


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


class CountingSource(VideoFileSource):
    frames = 0

    def read(self):
        image = super().read()
        self.frames += 1
        return image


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

    sent, rows, records, latencies, scores = [], [], [], [], {}
    shakes, rolls = [], []
    known = set()
    pipeline = build(args, detector, sent.append)
    start = datetime(2000, 1, 1, tzinfo=timezone.utc)  # only differences matter
    me = psutil.Process()
    cpu, wall, memory = me.cpu_times(), time.perf_counter(), 0
    writer, source = None, CountingSource(path)
    log = open(args.output / f"{path.stem}-frames.jsonl", "w", encoding="utf-8")
    try:
        for frame, health in replay(source, CameraConfig(sample_fps=args.fps)):
            sent.clear()
            detector.latest = []
            frame = replace(frame, received_at=start + timedelta(seconds=frame.timestamp))
            began = time.perf_counter()
            pipeline.process(frame, health)
            took = (time.perf_counter() - began) * 1000
            latencies.append(took)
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
            writer.write(draw(frame.image, record, objects, detections))
            if len(records) % 25 == 0:
                memory = max(memory, me.memory_info().rss)
    except SourceDisconnected:
        pass  # the summary says how much was read
    finally:
        log.close()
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
        "status": "PROCESSED" if source.frames >= 0.98 * expected else "INCOMPLETE",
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


def compare(labels, records, rows, videos):
    """(ground truth results, results of each scenario)."""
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
    marked = [r for r in labels if r[3] == "stationary" and r[0] in videos]
    if marked:
        truth["obstructions"] = score_obstructions(
            [(v, s, e, value) for v, s, e, _, value in marked if value != "none"],
            [(r["video"], r["time_s"]) for r in rows
             if r["event_type"] == "stationary_obstruction" and not r["update"]],
            {r[0] for r in marked})
    return truth or None, scenarios


def problems(args, summaries):
    """(what was seen, what to do). Only things that follow from the numbers."""
    found = []
    for v in summaries:
        name = v["video"]
        if "frames_analysed" not in v:
            found.append((f"{name}: {v['status'].lower()}, nothing was analysed",
                          "Copy the file again, or export it as MP4 (H.264)"))
            continue
        if v["status"] == "INCOMPLETE":
            found.append((f"{name}: only {v['frames_read']} of {v['frames_in_file']} frames "
                          "could be read", "Copy the file again. Results cover the first part"))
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
        ms = v["processing_ms"]
        lines += [
            "| | |", "|---|---|",
            f"| Length, picture | {v['duration_s']:.1f} s, {v['size'][0]}×{v['size'][1]}, "
            f"rotation mark {v['rotation_deg']}° |",
            f"| Frames read, analysed | {v['frames_read']} of {v['frames_in_file']}, "
            f"{v['frames_analysed']} |",
            f"| Camera health | {show(v['camera_states'])} |",
            f"| Visibility | {show(v['visibility'])} |",
            f"| Events | {show(v['events'])}; {v['event_updates']} updates, "
            f"{v['possible_duplicates']} possible duplicates |",
            f"| Decisions, once per object and frame | {show(v['decisions'])} |",
            f"| Reasons | {show(v['motion_reasons'])} |",
            f"| Camera movement | {describe(v['camera_motion'])} |",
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


def main(argv=None, detector=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--camera", choices=("moving", "fixed"), default="moving")
    parser.add_argument("--fps", type=float, default=5, help="pictures analysed a second")
    parser.add_argument("--mount", choices=MOUNTS, default="not_stated",
                        help="how the phone was held")
    parser.add_argument("--profile", type=Path, help="motorcycle profile, for --mount motorcycle")
    parser.add_argument("--telemetry", type=Path, help="the phone's sensors, one moving video")
    parser.add_argument("--video-starts-at", type=float, default=0.0,
                        help='telemetry time "t" at the first frame')
    parser.add_argument("--location", type=Path, help="positions only, one moving video")
    parser.add_argument("--reference", type=Path, help="clear-weather reference, fixed camera")
    parser.add_argument("--labels", type=Path, help="CSV made by a person, see docs/FOOTAGE_VALIDATION.md")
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
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if unknown := {r[0] for r in labels} - {v.name for v in args.videos}:
        print("Labels for videos that are not in this run:", ", ".join(sorted(unknown)))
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
    truth, scenarios = compare(labels, records, rows, {v.name for v in args.videos})
    found = problems(args, summaries)
    metrics = {"kind": "offline replay", "created": now.isoformat(timespec="seconds"),
               "camera": args.camera, "sample_fps": args.fps, "detector": detector.version,
               "speed_available": bool(args.location) or any(
                   (v.get("telemetry") or {}).get("speed_rows") for v in summaries),
               "mount": args.mount, "camera_place": args.geometry,
               "camera_measured": args.camera_measured, "videos": summaries,
               "ground_truth": truth, "scenarios": scenarios,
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
