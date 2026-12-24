"""A drawn road seen from a moving motorcycle, for testing geometry and motion.

Everything here is invented. It can show that the logic is right or wrong. It
says nothing about accuracy on real roads.
"""

from dataclasses import dataclass, field

import cv2
import numpy as np

W, H = 640, 360
HFOV_DEG, CAMERA_HEIGHT, HORIZON = 65.0, 1.2, 0.42
FOCAL = W / 2 / np.tan(np.radians(HFOV_DEG / 2))
_RNG = np.random.default_rng(11)
_GROUND = cv2.GaussianBlur(_RNG.integers(60, 130, (1024, 1024), np.uint8), (5, 5), 0)
_SKYLINE = cv2.GaussianBlur(_RNG.integers(40, 200, (256, 4096), np.uint8), (9, 9), 0)
AIRLIGHT = 205.0
_RAYS = np.dstack([*np.meshgrid((np.arange(W) - W / 2) / FOCAL, (np.arange(H) - H / 2) / FOCAL),
                   np.ones((H, W))]).astype(np.float32)


@dataclass
class Thing:
    ahead: float  # metres from the bike at time 0
    speed: float = 0.0  # along the road; negative comes towards the bike
    across: float = 0.0  # metres to the right of the bike's path
    width: float = 1.75
    height: float = 1.5
    label: str = "car"
    grey: int = 45


@dataclass
class Road:
    speed: float = 14.0
    things: list = field(default_factory=list)
    shake_deg: float = 0.0  # standard deviation of pitch
    lean_deg: float = 0.0
    fog: float = 0.0  # light lost per metre; 0.03 hides things beyond about 100 m
    light: float = 1.0
    blur: int = 0
    noise: float = 2.0
    seed: int = 0
    cutout: tuple | None = None  # (image, alpha) of a real vehicle

    def __post_init__(self):
        rng = np.random.default_rng(self.seed)
        self._rng = np.random.default_rng(self.seed + 1)
        # Two suspension-like wobbles of random phase.
        self._waves = [(f, rng.uniform(0, 6.28)) for f in (1.3, 2.9)]
        self._lean_phase = rng.uniform(0, 6.28)

    def travelled(self, t):
        return self.speed * t

    def attitude(self, t):
        pitch = sum(np.sin(6.28 * f * t + p) for f, p in self._waves) * self.shake_deg
        lean = np.sin(6.28 * 0.25 * t + self._lean_phase) * self.lean_deg * 1.41
        return np.radians(pitch), np.radians(lean)

    def _rotation(self, t):
        """World to camera. World is x right, y down, z ahead."""
        pitch, lean = self.attitude(t)
        base = np.arctan((HORIZON - 0.5) * H / FOCAL)
        p = pitch + base
        rx = np.array([[1, 0, 0], [0, np.cos(p), np.sin(p)], [0, -np.sin(p), np.cos(p)]])
        rz = np.array([[np.cos(lean), -np.sin(lean), 0], [np.sin(lean), np.cos(lean), 0],
                       [0, 0, 1]])
        return rz @ rx

    def project(self, t, points):
        cam = np.asarray(points, float) @ self._rotation(t).T
        return np.stack([W / 2 + FOCAL * cam[:, 0] / cam[:, 2],
                         H / 2 + FOCAL * cam[:, 1] / cam[:, 2]], 1)

    def distance(self, thing, t):
        return thing.ahead + thing.speed * t - self.travelled(t)

    def box(self, thing, t):
        """True box in pixels, cut at the picture edge, or None if not visible."""
        z = self.distance(thing, t)
        if z < 2:
            return None
        x0, x1 = thing.across - thing.width / 2, thing.across + thing.width / 2
        top = CAMERA_HEIGHT - thing.height
        p = self.project(t, [[x, y, z] for x in (x0, x1) for y in (top, CAMERA_HEIGHT)])
        (left, u), (r, d) = p.min(0), p.max(0)
        if r < 5 or left > W - 5 or d < 5 or u > H - 5:
            return None
        return max(left, 0), max(u, 0), min(r, W), min(d, H)

    def frame(self, t):
        right, down, front = np.moveaxis(_RAYS @ np.float32(self._rotation(t)), 2, 0)
        ground = down > 1e-3
        down_safe = np.maximum(down, 1e-6)
        z = CAMERA_HEIGHT / down_safe * front
        x = CAMERA_HEIGHT / down_safe * right
        along = z + float(self.travelled(t))
        grey = cv2.remap(_GROUND, (x * 60) % 1024, (along * 60) % 1024,
                         cv2.INTER_LINEAR).astype(np.float32)
        far = np.clip(z / 60, 0, 1)
        grey = grey * (1 - far) + 95 * far  # distant texture averages out
        on_road = np.abs(x) < 3.5
        grey = np.where(on_road, grey * 0.8, grey * 1.1)
        dashes = (np.abs(np.abs(x) - 1.75) < 0.08) & ((along % 9) < 3)
        grey = np.where(ground & dashes, 225, grey)
        # Hills and buildings a long way off, then plain sky.
        u = (right / front * 900 + 2048) % 4096
        v = -down / front * 900
        skyline = cv2.remap(_SKYLINE, u, v, cv2.INTER_LINEAR).astype(np.float32)
        hills = v < 60
        grey = np.float32(np.where(ground, grey, np.where(hills, skyline, 185)))
        depth = np.float32(np.where(ground, z, np.where(hills, 400, 5000)))
        image = np.repeat(grey[..., None], 3, 2)
        for thing in sorted(self._scenery(t) + self.things, key=lambda q: -self.distance(q, t)):
            self._draw(image, depth, thing, t)
        if self.fog:  # limited, because extremely small numbers are slow to multiply
            through = np.exp(-np.minimum(self.fog * depth, 20))[..., None]
            image -= AIRLIGHT
            image *= through
            image += AIRLIGHT
        image *= self.light
        if self.blur:
            image = cv2.blur(image, (self.blur, self.blur))
        image += self._rng.standard_normal(image.shape, np.float32) * np.float32(self.noise)
        return np.clip(image, 0, 255).astype(np.uint8)

    def _scenery(self, t):
        first = int(self.travelled(t) // 12)
        return [Thing((first + k) * 12.0, 0, side * (7 + (first + k) % 3), 0.5,
                      4 + (first + k) % 4, "tree", 30 + 40 * ((first + k) % 2))
                for k in range(1, 9) for side in (-1, 1)]

    def _draw(self, image, depth, thing, t):
        z = self.distance(thing, t)
        if z < 2:
            return
        x0, x1 = thing.across - thing.width / 2, thing.across + thing.width / 2
        top = CAMERA_HEIGHT - thing.height
        corners = self.project(t, [[x0, top, z], [x1, top, z], [x1, CAMERA_HEIGHT, z],
                                   [x0, CAMERA_HEIGHT, z]]).astype(np.float32)
        if self.cutout is not None and thing.label == "car":
            source, alpha = self.cutout
            shrink = (corners[1, 0] - corners[0, 0]) / source.shape[1]
            if shrink < 1:  # average the pixels, as a lens does, or edges turn jagged
                small = [max(4, round(n * shrink)) for n in source.shape[1::-1]]
                source, alpha = (cv2.resize(np.float32(a), small, interpolation=cv2.INTER_AREA)
                                 for a in (source, alpha))
        else:
            source = np.full((60, 70, 3), thing.grey, np.float32)
            source[8:24, 8:62] = 110
            alpha = np.ones((60, 70), np.float32)
        h, w = source.shape[:2]
        # Work on the part of the picture the thing covers.
        left, up = np.maximum(np.floor(corners.min(0)).astype(int) - 2, 0)
        right, low = np.minimum(np.ceil(corners.max(0)).astype(int) + 3, (W, H))
        if right <= left or low <= up:
            return
        corners = corners - np.float32([left, up])
        size = (int(right - left), int(low - up))
        m = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), corners)
        picture = cv2.warpPerspective(source.astype(np.float32), m, size)
        mask = cv2.warpPerspective(alpha.astype(np.float32), m, size)
        part = image[up:low, left:right]
        part[:] = part * (1 - mask[..., None]) + picture * mask[..., None]
        depth[up:low, left:right][mask > 0.5] = z
