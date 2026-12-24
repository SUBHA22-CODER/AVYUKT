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


def non_max_suppression(corners, scores, iou_limit) -> list[int]:
    """Indexes of the boxes to keep, best first. Same result as OpenCV's NMSBoxes."""
    order = np.argsort(-scores, kind="stable")
    areas = np.prod(corners[:, 2:] - corners[:, :2], axis=1)
    keep = []
    while len(order):
        best, rest = order[0], order[1:]
        keep.append(int(best))
        overlap = np.minimum(corners[best, 2:], corners[rest, 2:]) - np.maximum(
            corners[best, :2], corners[rest, :2])
        shared = np.prod(np.maximum(overlap, 0), axis=1)
        order = rest[shared <= iou_limit * (areas[best] + areas[rest] - shared)]
    return keep


class OpenCvRuntime:
    """Needs an OpenCV that was built with its dnn module."""

    def __init__(self, path):
        self._net = cv2.dnn.readNetFromONNX(str(path))

    def __call__(self, batch):
        self._net.setInput(batch)
        return self._net.forward()


class OrtRuntime:
    """ONNX Runtime. Needed on the UNO Q, whose OpenCV has no dnn module."""

    def __init__(self, path, threads=2):
        import onnxruntime
        onnxruntime.disable_telemetry_events()
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        self._session = onnxruntime.InferenceSession(
            str(path), options, providers=["CPUExecutionProvider"])
        self._input = self._session.get_inputs()[0].name

    def __call__(self, batch):
        return self._session.run(None, {self._input: batch})[0]


RUNTIMES = {"opencv": OpenCvRuntime, "onnxruntime": OrtRuntime}


class YoloxDetector:
    """YOLOX exported to ONNX, run on the CPU by a replaceable runtime."""

    def __init__(self, model_path, min_score=0.35, nms_iou=0.45, input_size=416,
                 runtime="opencv"):
        path = Path(model_path)
        if not path.is_file():
            raise FileNotFoundError(f"detector model not found: {path}")
        if isinstance(runtime, str):
            if runtime not in RUNTIMES:
                raise ValueError(f"detector runtime must be one of: {', '.join(RUNTIMES)}")
            runtime = RUNTIMES[runtime](path)
        self._run = runtime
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
        batch = padded.transpose(2, 0, 1)[None].astype(np.float32)
        return self._decode(self._run(batch)[0], scale, width, height)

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
        # Suppressing across classes stops one vehicle being both car and truck.
        chosen = non_max_suppression(corners, score, self._nms_iou)
        return [
            Detection(LANE_CLASSES[classes[best[i]]], float(score[i]),
                      tuple(float(v) for v in corners[i]))
            for i in chosen
        ]
