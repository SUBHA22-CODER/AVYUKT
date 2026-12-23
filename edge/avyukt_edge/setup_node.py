"""Prepare a camera installation from a short clip recorded in clear weather.

    python -m avyukt_edge.setup_node --config ../config/node.json --file clear.mp4

Writes the visibility reference named in the config, and a preview picture with
the lane (red) and visibility region (blue) drawn on it. Check the preview.
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

from .camera import SourceDisconnected, VideoFileSource, replay
from .node import NodeConfig
from .visibility import VisibilityReference


def prepare(config: NodeConfig, clip, preview, max_seconds=60) -> None:
    if config.visibility_reference is None:
        raise ValueError("the config has no visibility_reference path to write")
    images = []
    for frame, health in replay(VideoFileSource(clip)):
        if frame.timestamp > max_seconds:
            break
        if health.usable and frame.seq % 5 == 0:  # about one per second
            images.append(frame.image)
    reference = VisibilityReference.from_images(images, config.visibility_region)
    config.visibility_reference.parent.mkdir(parents=True, exist_ok=True)
    reference.save(config.visibility_reference)
    picture = images[0].copy()
    size = (picture.shape[1] - 1, picture.shape[0] - 1)
    for polygon, colour in (
        (config.visibility_region, (255, 80, 0)), (config.lane_polygon, (0, 0, 255))
    ):
        if polygon:
            points = np.round(np.array(polygon) * size).astype(np.int32)
            cv2.polylines(picture, [points], True, colour, 2)
    if not cv2.imwrite(str(preview), picture):
        raise OSError(f"cannot write {preview}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--file", required=True, help="clear-weather clip, 10 s or longer")
    parser.add_argument("--preview", default="lane_preview.png")
    args = parser.parse_args(argv)
    try:
        config = NodeConfig.load(args.config)
        prepare(config, args.file, args.preview)
    except (OSError, ValueError, TypeError, SourceDisconnected) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(f"wrote {config.visibility_reference} and {Path(args.preview).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
