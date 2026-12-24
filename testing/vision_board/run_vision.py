"""Run AVYUKT's motorcycle vision pipeline on a recorded video and measure it.

    python run_vision.py VIDEO MODEL --runtime onnxruntime --threads 4 --paced --seconds 70

Works on the UNO Q and on the laptop, so that both can be compared. Not a live camera.
--paced feeds 5 pictures a second in real time, as a phone would. Otherwise it runs as
fast as it can. The camera's place is not measured, and there is no position or speed.
"""

import argparse
import json
import platform
import resource_usage
import sys
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "edge")]
from avyukt_edge.camera import CameraConfig, VideoFileSource, replay  # noqa: E402
from avyukt_edge.detection import OrtRuntime, YoloxDetector  # noqa: E402
from avyukt_edge.mobile import MobilePipeline  # noqa: E402


class Timed:
    def __init__(self, detector):
        self.detector, self.version, self.ms, self.latest = detector, detector.version, [], []

    def detect(self, image):
        began = time.perf_counter()
        self.latest = self.detector.detect(image)
        self.ms.append((time.perf_counter() - began) * 1000)
        return self.latest


def spread(values):
    return {"median": round(float(np.median(values)), 1),
            "p95": round(float(np.percentile(values, 95)), 1), "max": round(max(values), 1)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("video")
    parser.add_argument("model")
    parser.add_argument("--runtime", choices=("opencv", "onnxruntime"), default="onnxruntime")
    parser.add_argument("--threads", type=int, default=2, help="only for onnxruntime")
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--fps", type=float, default=5)
    parser.add_argument("--paced", action="store_true")
    parser.add_argument("--once", action="store_true", help="stop at the end of the video")
    parser.add_argument("--detections", type=Path, help="write what was found in each picture")
    args = parser.parse_args()
    runtime = args.runtime
    if runtime == "onnxruntime":
        runtime = OrtRuntime(args.model, args.threads)
    detector = Timed(YoloxDetector(args.model, min_score=0.1, runtime=runtime))
    # Only the settings the pipeline reads. The node program itself is not used.
    config = SimpleNamespace(node_id="TEST", camera_id="file", simulated=False, camera=None,
                             haze=None, camera_measured=False)
    total, late, shown, log, events, seen = [], [], Counter(), [], [], Counter()
    usage = resource_usage.Watch()
    began = time.perf_counter()
    while time.perf_counter() - began < args.seconds and not (args.once and total):
        pipeline = MobilePipeline(config, events.append, detector)
        loop, day = time.perf_counter(), datetime(2000, 1, 1, tzinfo=timezone.utc)
        for frame, health in replay(VideoFileSource(args.video), CameraConfig(sample_fps=args.fps)):
            if args.paced:
                wait = loop + frame.timestamp - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
                late.append(max(0.0, -wait))
            frame = replace(frame, received_at=day + timedelta(seconds=frame.timestamp))
            start = time.perf_counter()
            pipeline.process(frame, health)
            total.append((time.perf_counter() - start) * 1000)
            found = [d for d in detector.latest if d.score >= 0.35]
            shown.update(d.label for d in found)
            seen[pipeline.visibility.visibility.value] += 1
            log.append({"t": round(frame.timestamp, 3), "found": [
                [d.label, round(d.score, 3), [round(float(v)) for v in d.box]] for d in found]})
            usage.look()
            if time.perf_counter() - began >= args.seconds:
                break
    wall = time.perf_counter() - began
    result = {
        "machine": platform.machine(), "python": platform.python_version(),
        "cv2": cv2.__version__, "numpy": np.__version__, "runtime": args.runtime,
        "threads": args.threads if args.runtime == "onnxruntime" else "all",
        "paced": args.paced, "seconds": round(wall, 1), "pictures": len(total),
        "pictures_per_second": round(len(total) / wall, 2),
        "detector_ms": spread(detector.ms), "pipeline_ms": spread(total),
        "late_ms": spread([v * 1000 for v in late]) if late else None,
        "detections": dict(shown), "visibility": dict(seen), "events": len(events)}
    print(json.dumps(result | usage.summary(wall)))
    if args.detections:
        args.detections.write_text("\n".join(map(json.dumps, log)))


if __name__ == "__main__":
    main()
