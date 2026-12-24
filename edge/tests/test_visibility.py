import cv2
import numpy as np
import pytest

from avyukt_edge.visibility import (
    Trend, VisibilityAnalyser, VisibilityClass, VisibilityConfig, VisibilityReference,
)

C = VisibilityClass
RNG = np.random.default_rng(5)
SCENE = np.repeat(cv2.GaussianBlur(
    RNG.integers(0, 255, (180, 320), dtype=np.uint8), (5, 5), 0)[..., None], 3, 2).astype(float)
SCENE = np.clip((SCENE - 127) * 3 + 110, 0, 255)


def shot(light=1.0, scene=SCENE, fog=200):
    image = scene * light + fog * (1 - light) + RNG.normal(0, 1.5, scene.shape)
    return np.clip(image, 0, 255).astype(np.uint8)


REFERENCE = VisibilityReference.from_images([shot() for _ in range(12)])


class Play:
    def __init__(self, reference=REFERENCE):
        self.analyser = VisibilityAnalyser(VisibilityConfig(), reference)
        self.now = 0.0

    def __call__(self, seconds, make, **options):
        for _ in range(int(seconds * 5)):
            self.now += 0.2
            result = self.analyser.update(make(), self.now, **options)
        return result

    def fog(self, seconds, start, end):
        begin = self.now
        return self(seconds, lambda: shot(start + (end - start) * (self.now - begin) / seconds))


@pytest.fixture
def play():
    return Play()


def test_classes_and_trend_follow_fog(play):
    clear = play(12, shot)
    assert (clear.visibility, clear.trend) == (C.CLEAR, Trend.STABLE)
    assert clear.score > 0.9 and clear.confidence > 0.9
    assert play.fog(12, 1.0, 0.45).trend is Trend.DETERIORATING
    assert play(12, lambda: shot(0.45)).visibility is C.REDUCED
    play.fog(8, 0.45, 0.15)
    assert play(8, lambda: shot(0.15)).visibility is C.SEVERE
    assert play.fog(12, 0.15, 1.0).trend is Trend.IMPROVING
    assert play(8, shot).visibility is C.CLEAR


def test_covered_lens_is_unknown_not_fog(play):
    play(10, shot)
    result = play(10, lambda: shot(0.02))
    assert (result.visibility, result.reason) == (C.UNKNOWN, "ABRUPT_DROP")
    assert play(10, shot).visibility is C.CLEAR


def test_starting_with_no_detail_is_unknown(play):
    assert play(10, lambda: shot(0.02), low_detail=True).visibility is C.UNKNOWN


def test_defocus_is_not_reported_as_fog(play):
    play(10, shot)
    for sigma in (2, 3, 5):
        blurred = cv2.GaussianBlur(SCENE, (0, 0), sigma)
        result = play(10, lambda: shot(scene=blurred))
        assert (result.visibility, result.reason) == (C.UNKNOWN, "POSSIBLE_BLUR")


def test_darkness_does_not_use_the_daytime_reference(play):
    result = play(5, lambda: shot(scene=SCENE * 0.2))
    assert result.reason == "LIGHTING_CHANGED"


def test_moderately_dimmer_light_is_still_clear(play):
    assert play(10, lambda: shot(scene=SCENE * 0.6)).visibility is C.CLEAR


def test_large_vehicle_does_not_change_the_class(play):
    scene = SCENE.copy()
    scene[60:150, 100:220] = 240
    assert play(10, lambda: shot(scene=scene)).visibility is C.CLEAR


def test_small_changes_at_the_threshold_do_not_flicker(play):
    play(8, lambda: shot(0.66))
    results = {play(8, lambda: shot(level)).visibility for level in (0.585, 0.62, 0.585)}
    assert results == {C.CLEAR}


def test_unusable_camera_and_missing_reference(play):
    play(10, shot)
    assert play.analyser.interrupted("CAMERA_FROZEN").visibility is C.UNKNOWN
    assert play(0.4, shot).reason == "COLLECTING_SAMPLES"
    assert Play(None)(5, shot).reason == "NOT_CALIBRATED"
    assert play(1, lambda: shot()[:100]).reason == "REFERENCE_MISMATCH"


def test_reference_round_trip_and_region(tmp_path):
    REFERENCE.save(tmp_path / "r.json")
    loaded = VisibilityReference.load(tmp_path / "r.json")
    assert Play(loaded)(5, shot).visibility is C.CLEAR
    region = [[0, 0.5], [1, 0.5], [1, 1], [0, 1]]
    lower = VisibilityReference.from_images([shot() for _ in range(10)], region)
    assert lower.used.sum() < REFERENCE.used.sum()
    assert not lower.used[:4].any()


def test_featureless_or_short_calibration_is_refused():
    with pytest.raises(ValueError, match="texture"):
        VisibilityReference.from_images([shot(0.0) for _ in range(10)])
    with pytest.raises(ValueError, match="at least 10"):
        VisibilityReference.from_images([shot()])


def test_headlight_glare_is_not_reported_as_fog(play):
    y, x = np.mgrid[:SCENE.shape[0], :SCENE.shape[1]]
    glow = 200 * np.exp(-((x - 170) ** 2 + (y - 80) ** 2) / (2 * 25 ** 2))[..., None]
    play(10, shot)
    result = play(10, lambda: np.clip(shot() + glow, 0, 255).astype(np.uint8))
    assert result.visibility in (C.CLEAR, C.UNKNOWN)
