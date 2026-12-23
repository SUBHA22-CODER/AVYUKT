"""Object detection behind a small interface, with a YOLOX ONNX implementation."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

# COCO classes that could plausibly block a lane. Rocks, fallen trees and other
# debris are not in COCO, so this detector cannot see them.
LANE_CLASSES = {
    0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck",
    15: "cat", 16: "dog", 17: "horse", 18: "sheep", 19: "cow",
}
VEHICLES = {"bicycle", "car", "motorcycle", "bus", "truck"}


@dataclass(frozen=True)
class Detection:
    label: str
    score: float
    box: tuple[float, float, float, float]  # x1, y1, x2, y2 in pixels


class Detector(Protocol):
    version: str

    def detect(self, image: np.ndarray) -> list[Detection]: ...


class YoloxDetector:
    """YOLOX exported to ONNX, run by OpenCV on the CPU."""

    def __init__(self, model_path, min_score=0.35, nms_iou=0.45, input_size=416):
        path = Path(model_path)
        if not path.is_file():
            raise FileNotFoundError(f"detector model not found: {path}")
        self._net = cv2.dnn.readNetFromONNX(str(path))
        self._size = input_size
        self._min_score = min_score
        self._nms_iou = nms_iou
        self.version = path.stem
        grids = []
        for stride in (8, 16, 32):
            n = input_size // stride
            x, y = np.meshgrid(np.arange(n), np.arange(n))
            grids.append(np.stack([x, y, np.full_like(x, stride)], -1).reshape(-1, 3))
        self._grid = np.concatenate(grids).astype(np.float32)

    def detect(self, image):
        height, width = image.shape[:2]
        scale = min(self._size / height, self._size / width)
        resized = cv2.resize(image, (round(width * scale), round(height * scale)))
        padded = np.full((self._size, self._size, 3), 114, np.uint8)
        padded[: resized.shape[0], : resized.shape[1]] = resized
        self._net.setInput(cv2.dnn.blobFromImage(padded))
        return self._decode(self._net.forward()[0], scale, width, height)

    def _decode(self, output, scale, width, height):
        classes = list(LANE_CLASSES)
        scores = output[:, 4:5] * output[:, 5:][:, classes]
        best = scores.argmax(1)
        score = scores.max(1)
        keep = score >= self._min_score
        if not keep.any():
            return []
        output, grid, best, score = output[keep], self._grid[keep], best[keep], score[keep]
        stride = grid[:, 2:]
        centre = (output[:, :2] + grid[:, :2]) * stride / scale
        size = np.exp(output[:, 2:4]) * stride / scale
        corners = np.concatenate([centre - size / 2, centre + size / 2], 1)
        corners = corners.clip(0, [width, height, width, height])
        boxes = np.concatenate([corners[:, :2], corners[:, 2:] - corners[:, :2]], 1)
        # Suppressing across classes stops one vehicle being both car and truck.
        chosen = cv2.dnn.NMSBoxes(
            boxes.tolist(), score.tolist(), self._min_score, self._nms_iou
        )
        return [
            Detection(LANE_CLASSES[classes[best[i]]], float(score[i]),
                      tuple(float(v) for v in corners[i]))
            for i in np.array(chosen).flatten()
        ]
