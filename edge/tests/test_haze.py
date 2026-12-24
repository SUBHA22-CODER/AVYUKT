"""Visibility from a moving bike, with no reference picture. Simulated fog only."""

import numpy as np
import pytest

from avyukt_edge.haze import HazeAnalyser
from avyukt_edge.motion import CameraGeometry
from avyukt_edge.visibility import VisibilityClass as C
from road_sim import CAMERA_HEIGHT, HFOV_DEG, HORIZON, Road, Thing

GEOMETRY = CameraGeometry(HFOV_DEG, CAMERA_HEIGHT, HORIZON)


def watch(road, seconds=8, fps=2):
    analyser = HazeAnalyser(GEOMETRY)
    for t in np.arange(0, seconds, 1 / fps):
        result = analyser.update(road.frame(t), t)
    return result


@pytest.mark.parametrize("fog, expected", [
    (0.0, C.CLEAR), (0.003, C.CLEAR), (0.02, C.REDUCED), (0.06, C.SEVERE), (0.12, C.SEVERE),
])
def test_classes_follow_fog(fog, expected):
    assert watch(Road(14, fog=fog, shake_deg=0.5, lean_deg=5)).visibility is expected


def test_ride_that_starts_in_fog_is_recognised():
    """There is no earlier clear picture to compare with."""
    assert watch(Road(14, fog=0.06), seconds=4).visibility is C.SEVERE


def test_vehicle_ahead_does_not_look_like_fog():
    road = Road(14, [Thing(12, 14), Thing(25, 14, across=3)])
    assert watch(road).visibility is C.CLEAR


def test_dark_pictures_are_unknown():
    result = watch(Road(14, light=0.12))
    assert (result.visibility, result.reason) == (C.UNKNOWN, "TOO_DARK")


@pytest.mark.parametrize("fog, expected", [(0.0, C.CLEAR), (0.06, C.SEVERE)])
def test_blur_is_not_mistaken_for_fog(fog, expected):
    assert watch(Road(14, blur=15, fog=fog)).visibility is expected


def test_moderately_dim_light_is_not_fog():
    assert watch(Road(14, light=0.55)).visibility is C.CLEAR


def test_plain_grey_picture_is_unknown_not_fog():
    analyser = HazeAnalyser(GEOMETRY)
    for i in range(10):
        result = analyser.update(np.full((360, 640, 3), 150, np.uint8), i * 0.5)
    assert result.visibility is C.UNKNOWN


def test_interruption_forgets_old_frames():
    analyser = HazeAnalyser(GEOMETRY)
    road = Road(14, fog=0.06)
    for t in np.arange(0, 6, 0.5):
        analyser.update(road.frame(t), t)
    assert analyser.interrupted("CAMERA_FROZEN").visibility is C.UNKNOWN
    assert analyser.update(road.frame(6.5), 6.5).reason == "COLLECTING_SAMPLES"
