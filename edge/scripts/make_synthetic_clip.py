"""Write a synthetic clip that exercises the camera health states.

It is drawn, not filmed. It proves plumbing only and must never be used as
evidence of accuracy on real roads.

    python scripts/make_synthetic_clip.py clips/synthetic.avi
"""

import sys
from pathlib import Path

import cv2
import numpy as np

FPS, SIZE = 10, (320, 240)


def road_frame(index, rng):
    image = np.full((SIZE[1], SIZE[0], 3), 170, np.uint8)
    cv2.fillPoly(image, [np.array([[120, 90], [200, 90], [310, 239], [10, 239]])], (70, 70, 70))
    y = 100 + index * 3 % 110
    cv2.rectangle(image, (145, y), (175, y + 22), (30, 30, 180), -1)
    noise = rng.normal(0, 3, image.shape)
    return np.clip(image + noise, 0, 255).astype(np.uint8)


def clip_frames():
    """10 s live, 20 s frozen, 5 s live, 5 s black, 5 s live."""
    rng = np.random.default_rng(0)
    index = 0
    for kind, seconds in (
        ("live", 10), ("frozen", 20), ("live", 5), ("black", 5), ("live", 5)
    ):
        for _ in range(seconds * FPS):
            if kind == "live":
                last = road_frame(index, rng)
                index += 1
            yield np.zeros_like(last) if kind == "black" else last


def write_clip(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, SIZE)
    if not writer.isOpened():
        raise RuntimeError(f"cannot write {path}")
    for frame in clip_frames():
        writer.write(frame)
    writer.release()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: make_synthetic_clip.py OUTPUT.avi")
    write_clip(sys.argv[1])
