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


def headlight(image, strength, size):
    """Adds a lamp at the horizon with a glow around it. size is a share of the height."""
    height, width = image.shape[:2]
    y, x = np.mgrid[:height, :width]
    away = np.hypot(x - 0.55 * width, y - HORIZON * height) / height
    glow = strength * np.exp(-(away / size) ** 2 / 2) + 255 * (away < 0.02)
    return np.clip(image + glow[..., None], 0, 255).astype(np.uint8)


def watch_glare(road, strength, size):
    analyser = HazeAnalyser(GEOMETRY)
    for t in np.arange(0, 4, 0.5):
        result = analyser.update(headlight(road.frame(t), strength, size), t)
    return result


@pytest.mark.parametrize("light", [1.0, 0.55, 0.3])
@pytest.mark.parametrize("strength, size", [(120, 0.1), (120, 0.2), (200, 0.1), (200, 0.2)])
def test_headlight_glare_in_clear_weather_is_not_fog(light, strength, size):
    result = watch_glare(Road(14, light=light), strength, size)
    assert result.visibility is C.UNKNOWN
    assert result.reason in ("GLARE", "TOO_DARK")


def test_a_small_distant_lamp_does_not_hide_the_road():
    assert watch_glare(Road(14), 40, 0.03).visibility is C.CLEAR
    assert watch_glare(Road(14, fog=0.06), 40, 0.03).visibility is C.SEVERE


def test_fog_is_recognised_again_after_the_glare_has_passed():
    analyser, road = HazeAnalyser(GEOMETRY), Road(14, fog=0.06)
    for t in np.arange(0, 6, 0.5):
        image = road.frame(t)
        result = analyser.update(headlight(image, 200, 0.2) if t < 2 else image, t)
    assert result.visibility is C.SEVERE


@pytest.mark.parametrize("fog, ahead, height, label, expected", [
    (0.0, 8, 1.6, "van", C.CLEAR), (0.0, 14, 1.6, "van", C.CLEAR), (0.0, 12, 3.2, "truck", C.CLEAR),
    (0.06, 14, 1.6, "van", C.SEVERE), (0.06, 12, 3.2, "truck", C.SEVERE),
    # A known weakness, older than the glare check: so close, it hides most of the foggy road.
    (0.06, 8, 1.6, "van", C.REDUCED),
])
def test_a_white_vehicle_is_not_glare(fog, ahead, height, label, expected):
    vehicle = Thing(ahead, 14, 0, 1.9, height, label, 250)
    assert watch(Road(14, [vehicle], fog=fog, lean_deg=5), seconds=4).visibility is expected


def test_a_sky_that_is_brighter_near_the_horizon_is_not_glare():
    analyser, road = HazeAnalyser(GEOMETRY), Road(14, shake_deg=0.5, lean_deg=8)
    for t in np.arange(0, 4, 0.5):
        image = road.frame(t).astype(float)
        rows = np.arange(len(image)) / (HORIZON * len(image))
        sky = image[..., 0] > 175
        image[sky] += (60 * np.clip(rows, 0, 1) - 40)[np.nonzero(sky)[0], None]
        result = analyser.update(np.clip(image, 0, 255).astype(np.uint8), t)
    assert result.visibility is C.CLEAR


def test_the_glare_check_can_be_switched_off_for_comparison():
    from avyukt_edge.haze import HazeConfig
    image = headlight(Road(14).frame(1), 200, 0.2)
    assert HazeAnalyser(GEOMETRY).measure(image) == (None, "GLARE")
    loss, reason = HazeAnalyser(GEOMETRY, HazeConfig(glare_check=False)).measure(image)
    assert reason is None and loss > 0.039  # the old fault
