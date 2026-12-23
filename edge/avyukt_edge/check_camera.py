"""Check a recorded clip or a live phone stream and report its health.

    python -m avyukt_edge.check_camera --file clips/synthetic.avi
    python -m avyukt_edge.check_camera --seconds 30     # uses AVYUKT_CAMERA_URL
"""

import argparse
import json
import logging
import os
import sys
import time
from collections import Counter

from .camera import (
    CameraConfig, CameraReader, NetworkStreamSource, SourceDisconnected,
    VideoFileSource, replay,
)


class _Report:
    def __init__(self):
        self.states = Counter()
        self._last = None

    def add(self, elapsed, health):
        self.states[health.state.value] += 1
        current = (health.state, health.reasons)
        if current != self._last:
            self._last = current
            print(f"[{elapsed:7.2f}s] {health.state.value} {' '.join(health.reasons)}")


def check_file(path, config) -> dict:
    report, frames, last, health = _Report(), 0, 0.0, None
    for frame, health in replay(VideoFileSource(path), config):
        report.add(frame.timestamp, health)
        frames, last = frames + 1, frame.timestamp
    return {
        "mode": "replay",
        "sampled_frames": frames,
        "last_sample_s": round(last, 2),
        "malformed_frames": health.malformed_frames if health else 0,
        "samples_per_state": dict(report.states),
    }


def check_stream(url, seconds, config) -> dict:
    report, frames = _Report(), 0
    reader = CameraReader(NetworkStreamSource(url), config)
    started = time.monotonic()
    with reader:
        try:
            while (elapsed := time.monotonic() - started) < seconds:
                frames += reader.get_frame(timeout=0.25) is not None
                report.add(elapsed, reader.health())
        except KeyboardInterrupt:
            print("stopping")
        health = reader.health()
    return {
        "mode": "live",
        "consumed_frames": frames,
        "dropped_frames": reader.dropped_frames,
        "received_fps": health.received_fps,
        "reconnects": health.reconnects,
        "malformed_frames": health.malformed_frames,
        "final_state": health.state.value,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", help="recorded clip; omit to use the live stream")
    parser.add_argument("--seconds", type=float, default=30, help="live check duration")
    parser.add_argument("--sample-fps", type=float, default=5)
    parser.add_argument("--max-width", type=int, default=1280)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        config = CameraConfig(sample_fps=args.sample_fps, max_width=args.max_width)
        if args.file:
            result = check_file(args.file, config)
            ok = result["sampled_frames"] > 0
        else:
            url = os.environ.get("AVYUKT_CAMERA_URL")
            if not url:
                parser.error("pass --file or set AVYUKT_CAMERA_URL")
            result = check_stream(url, args.seconds, config)
            ok = result["consumed_frames"] > 0
    except (SourceDisconnected, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
