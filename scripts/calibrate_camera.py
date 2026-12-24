"""Find out how the phone is mounted, from marks on level ground.

    python scripts/calibrate_camera.py --size 1920x1080 --height 1.12 --offset 0.0
        --mark 4,-1.5,402,871 --mark 4,1.5,1530,868 --mark 10,0,961,640 ...

Each mark: metres ahead of the lens, metres to the right of the bike's centre, and its
place in the picture (x from the left, y from the top). docs/CAMERA_CALIBRATION.md has
the steps. The result is checked against the height from a tape measure. It prints the
lines for config/motorcycle_profile.yaml and changes nothing.
"""

import argparse
import sys
from datetime import date

import numpy as np

MAX_HEIGHT_ERROR = 0.05  # of the height
MAX_MARK_ERROR = 0.006  # of the picture's width


def project(values, size, ahead, side):
    """Where a pinhole camera sees points on level ground. side: metres right of the lens."""
    focal, height, pitch, yaw, roll = values
    x, z = side * np.cos(yaw) - ahead * np.sin(yaw), side * np.sin(yaw) + ahead * np.cos(yaw)
    y, z = height * np.cos(pitch) - z * np.sin(pitch), height * np.sin(pitch) + z * np.cos(pitch)
    x, y = x * np.cos(roll) + y * np.sin(roll), y * np.cos(roll) - x * np.sin(roll)
    return np.concatenate([size[0] / 2 + focal * x / z, size[1] / 2 + focal * y / z])


def solve(size, marks, offset_m) -> dict:
    """Camera values that fit at least four marks best. Raises ValueError if they cannot."""
    width, height = size
    ahead, across, x, y = np.array(marks, float).T
    if len(ahead) < 4 or np.ptp(ahead) < 3 or np.ptp(across) < 1:
        raise ValueError("needs at least 4 marks, 3 m apart ahead and 1 m apart across")
    if ahead.min() <= 0:
        raise ValueError("marks must be ahead of the camera")
    seen, side = np.concatenate([x, y]), across - offset_m
    steps = np.array([width * 1e-4, 1e-4, 1e-5, 1e-5, 1e-5])
    values = np.array([width * 0.75, 1.1, 0.0, 0.0, 0.0])
    damping, off = 1e-3, seen - project(values, size, ahead, side)
    for _ in range(200):  # Levenberg-Marquardt
        slopes = np.stack([(project(values + step, size, ahead, side) - seen + off) / step.sum()
                           for step in np.diag(steps)], 1)
        square = slopes.T @ slopes
        change = np.linalg.solve(square + damping * np.diag(np.diag(square)), slopes.T @ off)
        trial = seen - project(values + change, size, ahead, side)
        if np.sum(trial**2) < np.sum(off**2):
            values, off, damping = values + change, trial, damping / 5
            if np.all(np.abs(change) < steps / 10):
                break
        else:
            damping *= 5
    focal, camera_height, pitch, yaw, roll = values
    if focal <= 0 or camera_height <= 0 or max(abs(pitch), abs(yaw), abs(roll)) > 0.8:
        raise ValueError("the marks do not fit a camera that looks ahead; check left and right")
    miss = np.hypot(*off.reshape(2, -1))
    return {
        "height_m": camera_height, "hfov_deg": np.degrees(2 * np.arctan(width / 2 / focal)),
        "horizon": 0.5 - focal * np.tan(pitch) / height, "pitch_deg": np.degrees(pitch),
        "yaw_deg": np.degrees(yaw), "roll_deg": np.degrees(roll),
        "worst_mark_px": float(miss.max()), "worst_mark": int(miss.argmax()) + 1}


def mark(text):
    values = [float(v) for v in text.split(",")]
    if len(values) != 4:
        raise ValueError
    return values


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--size", required=True, help="picture size, for example 1920x1080")
    parser.add_argument("--height", type=float, required=True, help="lens height by tape, metres")
    parser.add_argument("--offset", type=float, required=True, help="lens right of centre, metres")
    parser.add_argument("--mark", type=mark, action="append", required=True,
                        metavar="AHEAD,ACROSS,X,Y")
    args = parser.parse_args(argv)
    try:
        width, height = map(int, args.size.lower().split("x"))
        if width <= height:
            raise ValueError("the picture must be wider than high; mount the phone sideways")
        found = solve((width, height), args.mark, args.offset)
    except ValueError as error:
        parser.error(str(error))
    difference = found["height_m"] / args.height - 1
    print(f"Height from the marks {found['height_m']:.3f} m, by tape {args.height:.3f} m "
          f"({difference:+.1%})")
    print(f"Worst mark: number {found['worst_mark']}, {found['worst_mark_px']:.1f} pixels off")
    good = True
    if abs(difference) > MAX_HEIGHT_ERROR:
        good = False
        print("The marks and the tape measure do not agree. Measure again. Nothing to copy.")
    if found["worst_mark_px"] > MAX_MARK_ERROR * width:
        good = False
        print("A mark does not fit the others. Check its numbers. Nothing to copy.")
    if not good:
        return 1
    if abs(found["roll_deg"]) > 2:
        print(f"The picture is tilted by {found['roll_deg']:.1f} degrees. Straighten the mount "
              "and repeat; AVYUKT does not correct this.")
    how = f'source: "marks on the ground, {date.today().isoformat()}"'
    print("\nLines for the camera part of config/motorcycle_profile.yaml:")
    for name, digits in (("hfov_deg", 1), ("horizon", 3), ("pitch_deg", 1), ("yaw_deg", 1),
                         ("roll_deg", 1)):
        print(f"  {name}: {{value: {found[name]:.{digits}f}, status: MEASURED, {how}}}")
    how = f'source: "seen and measured by tape, {date.today().isoformat()}"'
    print(f"  height_m: {{value: {args.height}, status: MEASURED, {how}}}")
    print(f"  offset_m: {{value: {args.offset}, status: MEASURED, {how}}}")
    print(f"  orientation: {{value: landscape, status: MEASURED, {how}}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
