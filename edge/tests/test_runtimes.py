import cv2
import numpy as np
import pytest

from avyukt_edge.detection import YoloxDetector, non_max_suppression


def test_own_suppression_matches_opencv():
    """The UNO Q's OpenCV has no dnn module, so the project needs its own."""
    rng = np.random.default_rng(0)
    for _ in range(50):
        corner = rng.uniform(0, 100, (40, 2))
        corners = np.concatenate([corner, corner + rng.uniform(5, 60, (40, 2))], 1)
        scores = rng.uniform(0.35, 1, 40)
        boxes = np.concatenate([corner, corners[:, 2:] - corner], 1)
        expected = cv2.dnn.NMSBoxes(boxes.tolist(), scores.tolist(), 0.35, 0.45)
        assert list(non_max_suppression(corners, scores, 0.45)) == list(expected)


def test_no_boxes():
    assert len(non_max_suppression(np.zeros((0, 4)), np.zeros(0), 0.5)) == 0


class FakeRuntime:
    """Reports one car, 32 pixels square, centred at (64, 64)."""

    def __call__(self, batch):
        assert batch.shape == (1, 3, 416, 416) and batch.dtype == np.float32
        output = np.zeros((1, 3549, 85), np.float32)
        cell = 8 * 52 + 8  # stride 8, column 8, row 8
        output[0, cell, 2:4] = np.log(4)
        output[0, cell, 4], output[0, cell, 5 + 2] = 1, 0.9
        return output


def test_detector_accepts_any_runtime(tmp_path):
    model = tmp_path / "m.onnx"
    model.write_bytes(b"")
    detector = YoloxDetector(model, runtime=FakeRuntime())
    [found] = detector.detect(np.zeros((416, 416, 3), np.uint8))
    assert (found.label, round(found.score, 2)) == ("car", 0.9)
    assert np.allclose(found.box, (48, 48, 80, 80))


def test_unknown_runtime_is_refused(tmp_path):
    model = tmp_path / "m.onnx"
    model.write_bytes(b"")
    with pytest.raises(ValueError, match="runtime"):
        YoloxDetector(model, runtime="magic")
