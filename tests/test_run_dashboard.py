"""The dashboard program: taking over an uploaded video, and its port."""

import json
import socket
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import run_dashboard  # noqa: E402
from run_dashboard import Uploads, upload_settings  # noqa: E402
from run_demo import refuse_used_port  # noqa: E402


def ask(folder, name, content=None):
    if content is None:
        out = cv2.VideoWriter(str(folder / f"{name}.avi"), cv2.VideoWriter_fourcc(*"MJPG"),
                              10, (64, 48))
        for _ in range(5):
            out.write(np.zeros((48, 64, 3), np.uint8))
        out.release()
    else:
        (folder / f"{name}.avi").write_bytes(content)
    (folder / "request.json").write_text(json.dumps(
        {"id": name, "file": f"{name}.avi", "camera": "fixed", "road_top": 40}))


def status(folder):
    return json.loads((folder / "status.json").read_text())


def test_a_readable_video_is_taken_once(tmp_path):
    uploads = Uploads(tmp_path)
    assert uploads.take() is None
    ask(tmp_path, "one")
    assert uploads.take()["id"] == "one"
    assert status(tmp_path) == {"id": "one", "state": "CHECKING"}
    assert uploads.take() is None


def test_an_unreadable_video_leaves_the_running_one_alone(tmp_path):
    uploads = Uploads(tmp_path)
    ask(tmp_path, "one")
    uploads.started(uploads.take())
    ask(tmp_path, "two", b"not a video")
    assert uploads.take() is None
    assert status(tmp_path) == {"id": "two", "state": "FAILED", "reason": "UNREADABLE"}
    assert json.loads((tmp_path / "current.json").read_text())["file"] == "one.avi"
    assert not (tmp_path / "two.avi").exists()


def test_only_the_playing_upload_is_kept(tmp_path):
    uploads = Uploads(tmp_path)
    for name in ("one", "two"):
        ask(tmp_path, name)
        uploads.started(uploads.take())
    assert [f.name for f in tmp_path.glob("*.avi")] == ["two.avi"]
    assert status(tmp_path) == {"id": "two", "state": "RUNNING"}


def test_camera_choice_never_claims_a_real_place_or_speed():
    fixed = upload_settings({"camera": "fixed", "road_top": 40})
    assert fixed["mode"] == "roadside" and fixed["simulated"] is True
    assert fixed["lane_polygon"] == [[0, 0.4], [1, 0.4], [1, 1], [0, 1]]
    ride = upload_settings({"camera": "motorcycle", "road_top": 40})
    assert ride["mode"] == "mobile" and ride["camera_measured"] is False
    assert "latitude" not in ride


def test_a_port_that_another_program_uses_is_refused():
    with socket.create_server(("127.0.0.1", 0)) as other:
        with pytest.raises(SystemExit, match="in use"):
            refuse_used_port(other.getsockname()[1])


def test_a_demo_is_offered_only_if_its_video_is_here(tmp_path, monkeypatch):
    monkeypatch.setattr(run_dashboard, "FOOTAGE", tmp_path)
    monkeypatch.setattr(run_dashboard, "OWN_RIDES", tmp_path / "own")
    assert run_dashboard.demos() == ["ride"]  # drawn when it is needed
    (tmp_path / "manhole").mkdir()
    (tmp_path / "manhole" / "manhole.webm").write_bytes(b"x")
    assert run_dashboard.demos() == ["ride", "car"]
    (tmp_path / "own").mkdir()
    (tmp_path / "own" / "my ride.mp4").write_bytes(b"x")
    assert run_dashboard.demos() == ["ride", "car", "night"]
    video, settings, more = run_dashboard.demo("night")
    assert video.name == "my ride.mp4" and more == []
    assert settings["mode"] == "mobile" and "latitude" not in settings  # nothing is made up


def test_the_drawn_ride_is_marked_as_simulated(tmp_path, monkeypatch):
    drawn = []
    monkeypatch.setattr(run_dashboard, "draw_ride", lambda: drawn.append(1) or (
        tmp_path / "r.webm", tmp_path / "r.json"))
    video, settings, more = run_dashboard.demo("ride")
    assert drawn and settings["simulated"] is True and "drawn" in settings["label"].lower()
    assert video == tmp_path / "r.webm" and more == ["--location", str(tmp_path / "r.json")]


def test_a_demo_needs_no_upload(tmp_path):
    uploads = Uploads(tmp_path)
    (tmp_path / "request.json").write_text('{"id": "d1", "demo": "car"}')
    assert uploads.take() == {"id": "d1", "demo": "car"}
    uploads.started({"id": "d1", "demo": "car", "file": "C:/somewhere/car.webm"})
    assert json.loads((tmp_path / "current.json").read_text())["file"].endswith("car.webm")
