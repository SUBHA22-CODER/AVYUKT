"""Build the demo clips: a real photo of a vehicle moved over a drawn road.

    python scripts/make_demo_clip.py

The vehicle is cut from samples/dog.jpg, so the real detector has a real object
to find. The road and fog are drawn. It demonstrates the pipeline and must never
be used as evidence of accuracy on real roads.
"""

from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FPS, WIDTH, HEIGHT = 10, 640, 360
SECONDS = 76


def background():
    rng = np.random.default_rng(3)
    # Smoothed noise gives the scene the texture that fog then hides.
    texture = cv2.resize(rng.normal(0, 1, (90, 160)).astype(np.float32), (WIDTH, HEIGHT))
    scene = np.empty((HEIGHT, WIDTH, 3), np.float32)
    scene[:] = (70, 110, 80)
    scene += texture[..., None] * 32
    scene[:110] = (190, 170, 150)
    for x in range(10, WIDTH, 46):  # trees along the horizon
        cv2.circle(scene, (x, 100), 26, (45, 75, 50), -1)
    road = np.zeros((HEIGHT, WIDTH), np.uint8)
    cv2.fillPoly(road, [np.array([[262, 115], [378, 115], [575, 360], [65, 360]])], 1)
    asphalt = 88 + texture * 9
    scene[road == 1] = asphalt[road == 1][:, None]
    for x0, x1 in ((266, 80), (374, 560)):
        cv2.line(scene, (x0, 116), (x1, HEIGHT), (215, 215, 215), 4)
    return scene


def vehicle():
    photo = cv2.imread(str(ROOT / "samples" / "dog.jpg"))
    if photo is None:
        raise SystemExit("samples/dog.jpg is missing; see README.md")
    mask = np.zeros(photo.shape[:2], np.uint8)
    cv2.grabCut(photo, mask, (464, 74, 230, 100), np.zeros((1, 65)), np.zeros((1, 65)),
                5, cv2.GC_INIT_WITH_RECT)
    alpha = np.isin(mask, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.float32)
    alpha = cv2.GaussianBlur(alpha, (3, 3), 0)
    return photo[74:174, 464:694].astype(np.float32), alpha[74:174, 464:694]


def place(scene, cutout, bottom, width):
    image, alpha = cutout
    height = round(width * image.shape[0] / image.shape[1])
    image, alpha = cv2.resize(image, (width, height)), cv2.resize(alpha, (width, height))
    x, y = (WIDTH - width) // 2, bottom - height
    y2 = min(bottom, HEIGHT)
    if y2 <= 0 or y >= HEIGHT:
        return
    part, blend = image[: y2 - y], alpha[: y2 - y, :, None]
    scene[y:y2, x:x + width] = scene[y:y2, x:x + width] * (1 - blend) + part * blend


def vehicle_position(t):
    """(bottom, width) in pixels. Arrives by 7 s, stops, drives off from 32 s."""
    if t < 4 or t > 35:
        return None
    if t < 7:
        progress = (t - 4) / 3
        return round(140 + 130 * progress), round(80 + 110 * progress)
    if t < 32:
        return 270, 190
    progress = (t - 32) / 3
    return round(270 - 130 * progress), round(190 - 110 * progress)


def light_through_fog(t):
    """Fraction of light that gets through the fog at time t."""
    return float(np.interp(t, [38, 44, 52, 57, 65, 72], [1, 0.45, 0.45, 0.13, 0.13, 1]))


def write(path, first_s, seconds):
    path.parent.mkdir(exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise SystemExit(f"cannot write {path}")
    rng = np.random.default_rng(4)
    base, cutout = background(), vehicle()
    for index in range(seconds * FPS):
        t = first_s + index / FPS
        scene = base.copy()
        if position := vehicle_position(t):
            place(scene, cutout, *position)
        clear = light_through_fog(t)
        scene = scene * clear + 205 * (1 - clear)
        scene += rng.normal(0, 2, scene.shape)
        writer.write(np.clip(scene, 0, 255).astype(np.uint8))
    writer.release()
    print(path)


def main():
    write(ROOT / "clips" / "demo.avi", 0, SECONDS)
    # Before the vehicle arrives and the fog forms: the calibration clip.
    write(ROOT / "clips" / "clear.avi", -14, 14)


if __name__ == "__main__":
    main()
