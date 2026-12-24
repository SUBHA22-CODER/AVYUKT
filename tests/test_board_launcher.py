"""The program that starts the camera program on the UNO Q."""

import importlib.util
from pathlib import Path

import run_phone

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("run_node", ROOT / "scripts/board/run_node.py")
run_node = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_node)


def test_stops_a_hot_board_and_only_a_hot_one():
    assert run_node.too_hot(lambda: 69.9) is None
    assert run_node.too_hot(lambda: None) is None  # no sensor, as on a laptop
    assert "70.0" in run_node.too_hot(lambda: 70.0)


def test_board_uses_the_runtime_that_was_measured_fastest():
    assert run_phone.ON_BOARD["detector_runtime"] == "opencv"
    assert "avyukt-vision/venv" in run_phone.BOARD_PYTHON
