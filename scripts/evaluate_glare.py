"""Count both errors of the glare check on drawn pictures, for several limits.

    python scripts/evaluate_glare.py     # about a minute

80 clear rides with a lamp (SEVERE is a false alarm) and 30 rides in dense fog with a
lamp (anything but SEVERE is a missed warning). Everything is drawn, so the numbers
compare settings with each other. They are not an accuracy on real roads.
"""

import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / p) for p in ("edge", "edge/tests")]
from road_sim import CAMERA_HEIGHT, HFOV_DEG, HORIZON, Road  # noqa: E402

from avyukt_edge.haze import HazeAnalyser, HazeConfig  # noqa: E402
from avyukt_edge.motion import CameraGeometry  # noqa: E402

LIMITS = {
    "check off": {"glare_check": False}, "area 0.01": {"glare_min_area": 0.01},
    "area 0.02 (default)": {}, "area 0.04": {"glare_min_area": 0.04},
    "area 0.08": {"glare_min_area": 0.08}, "soft 0.5": {"glare_soft_share": 0.5},
    "soft 0.7": {"glare_soft_share": 0.7},
}
CLEAR = [("clear", {"light": light}, strength, size, 6) for light in (1, .55, .3, .12)
         for strength in (60, 120, 200, 300) for size in (.05, .1, .2, .4, .8)]
FOG = [("fog", {"light": light, "fog": .06}, strength, size, 3) for light in (1, .55)
       for strength in (40, 120, 200) for size in (.02, .03, .05, .1, .2)]


def ride(case):
    kind, look, strength, size, seconds = case
    road = Road(14, **look)
    analysers = {name: HazeAnalyser(CameraGeometry(HFOV_DEG, CAMERA_HEIGHT, HORIZON),
                                    HazeConfig(**limit)) for name, limit in LIMITS.items()}
    results = {}
    for t in np.arange(0, seconds, .5):
        image = road.frame(t)
        height, width = image.shape[:2]
        y, x = np.mgrid[:height, :width]
        away = np.hypot(x - .55 * width, y - HORIZON * height) / height
        glow = strength * np.exp(-(away / size) ** 2 / 2) + 255 * (away < .02)
        image = np.clip(image + glow[..., None], 0, 255).astype(np.uint8)
        for name, analyser in analysers.items():
            results[name] = analyser.update(image, t).visibility.value
    return kind, results


def main():
    counts = {name: {"clear": Counter(), "fog": Counter()} for name in LIMITS}
    with ProcessPoolExecutor(2) as pool:
        for kind, results in pool.map(ride, CLEAR + FOG, chunksize=5):
            for name, result in results.items():
                counts[name][kind][result] += 1
    states = ("SEVERE", "REDUCED", "UNKNOWN", "CLEAR")
    print("SIMULATED pictures only.\n")
    print("| Limit | Clear road with lamp: " + " / ".join(states)
          + " | Dense fog with lamp: " + " / ".join(states) + " |\n|---|---|---|")
    for name, by_kind in counts.items():
        print(f"| {name} | " + " | ".join(
            " / ".join(str(by_kind[kind][s]) for s in states) for kind in ("clear", "fog")) + " |")


if __name__ == "__main__":
    main()
