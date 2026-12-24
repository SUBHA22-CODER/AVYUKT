"""The motorcycle's profile, and calculating the camera's place from marks on the ground."""

import json
import re

import numpy as np
import pytest

from avyukt_edge.profile import ProfileError, load
from calibrate_camera import main as calibrate, solve
from profile_report import main as report
from run_demo import ROOT

EMPTY = ROOT / "config" / "motorcycle_profile.yaml"
GOOD = {"orientation": "landscape", "height_m": 1.12, "offset_m": 0.05, "hfov_deg": 68,
        "horizon": 0.45, "yaw_deg": 1.0, "roll_deg": 0.5}


def profile(tmp_path, status="MEASURED", **values):
    text = EMPTY.read_text(encoding="utf-8")
    for name, value in values.items():
        line = f'{name}: {{value: {value}, status: {status}, source: "test"}}'
        text, count = re.subn(rf"\b{name}: NOT_MEASURED", line, text)
        assert count == 1, name
    path = tmp_path / "profile.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_delivered_profile_claims_nothing():
    empty = load(EMPTY)
    assert {e.status for e in empty.entries.values()} == {"NOT_MEASURED"}
    camera, measured, open_points = empty.camera()
    assert camera == {} and measured is False
    assert "camera.height_m: NOT_MEASURED" in open_points


def test_a_fully_measured_camera_is_used(tmp_path):
    camera, measured, open_points = load(profile(tmp_path, **GOOD)).camera()
    assert measured is True and open_points == []
    assert camera == {"height_m": 1.12, "offset_m": 0.05, "hfov_deg": 68.0, "horizon": 0.45,
                      "yaw_deg": 1.0}


def test_estimated_values_are_used_but_do_not_count_as_measured(tmp_path):
    camera, measured, open_points = load(profile(tmp_path, "ESTIMATED", **GOOD)).camera()
    assert camera["height_m"] == 1.12 and measured is False
    assert "camera.height_m: ESTIMATED" in open_points


@pytest.mark.parametrize("wrong, word", [
    ({"roll_deg": 6}, "roll"), ({"orientation": "portrait"}, "landscape")])
def test_a_mount_the_program_cannot_correct_does_not_count_as_measured(tmp_path, wrong, word):
    _, measured, open_points = load(profile(tmp_path, **GOOD | wrong)).camera()
    assert measured is False and any(word in p for p in open_points)


@pytest.mark.parametrize("change", [
    ("height_m: NOT_MEASURED", "height_m: 1.1"),  # a number without saying where it is from
    ("height_m: NOT_MEASURED", 'height_m: {value: 9, status: MEASURED, source: "x"}'),
    ("height_m: NOT_MEASURED", 'height_m: {value: 1.1, status: GUESSED, source: "x"}'),
    ("height_m: NOT_MEASURED", 'height_m: {value: 1.1, status: MEASURED, source: ""}'),
    ("height_m: NOT_MEASURED", "heigth_m: NOT_MEASURED"), ("camera:", "kamera:"),
    ("  fuse_a: NOT_MEASURED", ""),
])
def test_mistakes_in_the_profile_are_refused(tmp_path, change):
    path = tmp_path / "p.yaml"
    path.write_text(EMPTY.read_text(encoding="utf-8").replace(*change), encoding="utf-8")
    with pytest.raises(ProfileError):
        load(path)


def test_the_overview_separates_measured_from_unknown(tmp_path):
    out = tmp_path / "overview.md"
    path = profile(tmp_path, height_m=1.12)
    assert report(["--profile", str(path), "--output", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.index("camera.height_m") < text.index("## NOT_MEASURED")
    assert "not ready" in text.lower()


def marks(height=1.12, hfov=68, pitch=-2.5, yaw=1.5, roll=1.0, offset=0.05, noise=0.0):
    """Where a pinhole camera on an upright bike sees marks on level ground."""
    w, h = 1920, 1080
    f = w / 2 / np.tan(np.radians(hfov / 2))
    p, y, r = np.radians([pitch, yaw, roll])
    turn = np.array([[np.cos(y), 0, -np.sin(y)], [0, 1, 0], [np.sin(y), 0, np.cos(y)]])
    tilt = np.array([[1, 0, 0], [0, np.cos(p), -np.sin(p)], [0, np.sin(p), np.cos(p)]])
    spin = np.array([[np.cos(r), np.sin(r), 0], [-np.sin(r), np.cos(r), 0], [0, 0, 1]])
    rng, result = np.random.default_rng(1), []
    for ahead in (4, 6, 10, 15):
        for across in (-1.5, 0, 1.5):
            a = spin @ tilt @ turn @ np.array([across - offset, height, ahead])
            at = np.array([w / 2 + f * a[0] / a[2], h / 2 + f * a[1] / a[2]])
            result.append((ahead, across, *(at + rng.normal(0, noise, 2))))
    return (w, h), result


@pytest.mark.parametrize("roll", [-2, 0, 2])
def test_calibration_recovers_the_true_camera(roll):
    size, seen = marks(roll=roll, noise=1.0)
    found = solve(size, seen, offset_m=0.05)
    assert found["height_m"] == pytest.approx(1.12, abs=0.03)
    assert found["hfov_deg"] == pytest.approx(68, abs=1.5)
    assert found["yaw_deg"] == pytest.approx(1.5, abs=0.3)
    assert found["roll_deg"] == pytest.approx(roll, abs=0.3)
    f = 960 / np.tan(np.radians(34))
    assert found["horizon"] == pytest.approx(0.5 - f * np.tan(np.radians(-2.5)) / 1080, abs=0.006)
    assert found["pitch_deg"] == pytest.approx(-2.5, abs=0.3)


def arguments(size, seen):
    return ["--size", f"{size[0]}x{size[1]}", "--offset", "0.05",
            *sum((["--mark", ",".join(f"{v:.2f}" for v in m)] for m in seen), [])]


def test_calibration_checks_itself_with_the_tape_measure(capsys):
    size, seen = marks()
    assert calibrate([*arguments(size, seen), "--height", "1.13"]) == 0
    assert "height_m: {value: 1.1" in capsys.readouterr().out
    assert calibrate([*arguments(size, seen), "--height", "1.40"]) == 1
    said = capsys.readouterr().out
    assert "do not agree" in said and "status: MEASURED" not in said


def test_a_mark_at_the_wrong_place_is_noticed(capsys):
    size, seen = marks()
    seen[4] = (seen[4][0], seen[4][1], seen[4][2] + 60, seen[4][3] + 40)
    assert calibrate([*arguments(size, seen), "--height", "1.12"]) == 1


@pytest.mark.parametrize("keep", [slice(0, 3), slice(1, None, 3)])
def test_too_few_marks_or_marks_in_one_line_are_refused(keep):
    size, seen = marks()
    with pytest.raises(ValueError):
        solve(size, seen[keep], offset_m=0)


def test_the_node_settings_from_a_profile_are_valid(tmp_path):
    from avyukt_edge.node import NodeConfig
    camera, measured, _ = load(profile(tmp_path, **GOOD)).camera()
    config = NodeConfig("B", None, None, "http://x", mode="mobile", camera=camera,
                        camera_measured=measured)
    assert config.camera_measured is True and json.dumps(camera)
