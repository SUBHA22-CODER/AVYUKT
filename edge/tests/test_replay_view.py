"""What the camera program tells the replay page about a recorded video."""

import base64
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from avyukt_edge.camera import CameraReader, VideoFileSource
from avyukt_edge.camera.frames import Frame
from avyukt_edge.motion import Motion, Sighting
from avyukt_edge.node import main
from avyukt_edge.replay_view import ReplayView
from avyukt_edge.visibility import VisibilityClass


def frame(n, connection=1):
    return Frame(np.zeros((80, 60, 3), np.uint8), n, 100 + n / 5, datetime.now(timezone.utc),
                 connection, number=1 + 6 * n, media_time=n / 5)


def pipeline(*tracks, clear=False):
    return SimpleNamespace(
        sightings=[(t, Sighting(Motion.UNKNOWN, "NO_SPEED")) for t in tracks],
        decision=lambda track, sighting: "UNCERTAIN", location_state="NOT_CONFIGURED",
        visibility=SimpleNamespace(
            visibility=VisibilityClass.CLEAR if clear else VisibilityClass.UNKNOWN,
            reason="" if clear else "TOO_DARK", score=None,
            trend=SimpleNamespace(value="UNKNOWN")))


def track(seen, label="car", score=0.8, seen_as=None):
    return SimpleNamespace(id=1, label=label, seen_as=seen_as or label, score=score, box=(1.0, 2.0, 30.0, 40.0),
                           last_seen=seen)


HEALTH = SimpleNamespace(state=SimpleNamespace(value="ONLINE"), reasons=())


@pytest.fixture
def view(tmp_path):
    return ReplayView(tmp_path / "view.json", "BIKE", "Road", "ride.mp4", simulated=False)


def shown(view):
    return json.loads(view.path.read_text())


def test_a_box_is_named_after_what_is_seen_now(view):
    # A person who took over the box of a passing car was still called a car.
    view.show(frame(3), HEALTH, pipeline(track(100.6, seen_as="person")), now=100.8, skipped=0)
    assert shown(view)["objects"][0]["label"] == "person"
    assert shown(view)["totals"]["detected"] == {"person": 1}


def test_the_tracker_remembers_the_latest_name():
    from avyukt_edge.detection import Detection
    from avyukt_edge.tracking import Tracker
    tracker = Tracker()
    for n, label in enumerate(("car", "car", "person")):
        found, = tracker.update([Detection(label=label, score=0.8, box=(1, 2, 30, 40))], n / 5)
    assert (found.label, found.seen_as) == ("car", "person")


def test_picture_boxes_and_numbers_belong_to_the_same_frame(view):
    view.show(frame(3), HEALTH, pipeline(track(100.6)), now=100.8, skipped=0)
    data = shown(view)
    assert (data["frame"], data["video_time_s"]) == (19, 0.6)
    assert data["objects"] == [{"box": [1, 2, 30, 40], "label": "car", "score": 0.8,
                                "decision": "UNCERTAIN", "reason": "NO_SPEED"}]
    picture = cv2.imdecode(np.frombuffer(base64.b64decode(data["picture"]), np.uint8), 1)
    assert picture.shape == (80, 60, 3)


def test_an_object_from_an_earlier_picture_is_not_drawn(view):
    view.show(frame(3), HEALTH, pipeline(track(100.4)), now=100.8, skipped=0)
    assert shown(view)["objects"] == []


def test_totals_count_what_happened_and_restart_with_the_video(view):
    view.show(frame(0), HEALTH, pipeline(track(100)), now=100.1, skipped=0)
    view.show(frame(1), HEALTH, pipeline(track(100.2, score=0.2), clear=True), now=100.5, skipped=2)
    view.event({"event_type": "stationary_obstruction", "validation_state": "CANDIDATE"})
    view.event({"event_type": "camera_fault", "validation_state": "CONFIRMED"})
    view.close()
    data = shown(view)
    total = data["totals"]
    assert (total["analysed"], total["skipped"], total["read"]) == (2, 2, 7)
    assert total["detected"] == {"car": 1}  # the weak one was only followed
    assert total["decisions"] == {"UNCERTAIN": 2} and total["reasons"] == {"NO_SPEED": 2}
    assert total["visibility"] == {"UNKNOWN": 1, "CLEAR": 1}
    assert (total["candidates"], total["confirmed"], total["faults"]) == (1, 0, 1)
    assert total["delay_ms_mean"] == pytest.approx(200)
    assert data["finished"]
    view.show(frame(0, connection=2), HEALTH, pipeline(), now=100.1, skipped=2)
    data = shown(view)
    assert (data["pass"], data["totals"]["analysed"], data["totals"]["skipped"]) == (2, 1, 0)
    assert not data["finished"]


def test_a_reader_that_holds_the_file_does_not_stop_the_node(view, monkeypatch):
    def refuse(*_):
        raise PermissionError
    monkeypatch.setattr("avyukt_edge.replay_view.os.replace", refuse)
    view.show(frame(0), HEALTH, pipeline(), now=100.1, skipped=0)


def test_reader_numbers_the_pictures_of_the_file(tmp_path):
    path = str(tmp_path / "clip.avi")
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 30, (64, 48))
    for _ in range(31):
        writer.write(np.full((48, 64, 3), 90, np.uint8))
    writer.release()
    got = []
    with CameraReader(VideoFileSource(path, realtime=True)) as reader:
        while reader.running:
            if picture := reader.get_frame(0.2):
                got.append((picture.number, round(picture.media_time, 1)))
    assert got[0] == (1, 0.0) and got[-1][0] > 20
    assert all(abs((n - 1) / 30 - t) < 0.06 for n, t in got)


def test_a_live_camera_is_never_written_to_a_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AVYUKT_NODE_KEY", "k")
    monkeypatch.setenv("AVYUKT_CAMERA_URL", "http://127.0.0.1:9/video")
    config = tmp_path / "n.json"
    config.write_text(json.dumps({"node_id": "N", "mode": "mobile", "backend_url": "http://x"}))
    assert main(["--config", str(config), "--view", str(tmp_path / "v.json")]) == 2
    assert "--view needs --file" in capsys.readouterr().err


def test_page_can_follow_the_video_and_misses_no_result(view):
    for n in range(12):
        view.show(frame(n), HEALTH, pipeline(track(100 + n / 5)), now=100.3 + n / 5, skipped=0)
    data = shown(view)
    assert data["behind_s"] == pytest.approx(0.3)
    assert [r["video_time_s"] for r in data["recent"]] == [n / 5 for n in range(2, 12)]
    assert data["recent"][-1]["objects"] == data["objects"]
    view.show(frame(0, connection=2), HEALTH, pipeline(), now=100.1, skipped=0)
    assert len(shown(view)["recent"]) == 1


def test_a_fixed_camera_shows_its_stopped_objects_and_the_lane(view):
    from avyukt_edge.obstruction import Obstruction, Stage
    item = Obstruction("obstruction-1", Stage.CONFIRMED, "car", 0.83, True, (1.0, 2.0, 30.0, 40.0),
                       16.24, ())
    unsure = Obstruction("obstruction-2", Stage.CANDIDATE, "bus", 0.5, True, (3.0, 4.0, 9.0, 9.0),
                         6.0, ("POSSIBLE_QUEUE",))
    fixed = SimpleNamespace(
        obstructions=[item, unsure], visibility=pipeline().visibility,
        detections=[SimpleNamespace(label="car", score=0.9, box=(1.0, 2.0, 30.0, 40.0)),
                    SimpleNamespace(label="truck", score=0.6, box=(50.0, 2.0, 59.0, 40.0))])
    view.lane = [[0, 0], [1, 0], [1, 1]]
    view.show(frame(3), HEALTH, fixed, now=100.8, skipped=0)
    data = shown(view)
    assert data["lane"] == [[0, 0], [1, 0], [1, 1]]
    assert data["location_state"] == "FIXED_CAMERA"
    assert [(o["label"], o["decision"], o["reason"]) for o in data["objects"]] == [
        ("car", "CONFIRMED_OBSTRUCTION", "stopped 16 s"),
        ("bus", "STATIONARY_CANDIDATE", "POSSIBLE_QUEUE"),
        ("truck", "NOT_STOPPED_IN_LANE", "NONE")]
    assert data["totals"]["detected"] == {"car": 1, "truck": 1}


def test_fixed_pipeline_keeps_the_latest_detections_only():
    from test_node import CONFIG

    from avyukt_edge.camera import CameraState
    from avyukt_edge.node import Pipeline
    found = [SimpleNamespace(label="car", score=0.9, box=(1.0, 2.0, 30.0, 40.0))]
    detector = SimpleNamespace(detect=lambda image: found, version="d")
    fixed = Pipeline(CONFIG, lambda payload: None, detector)
    good = SimpleNamespace(usable=True, state=CameraState.ONLINE, reasons=())
    fixed.process(frame(0), good)
    assert fixed.detections == found
    fixed.process(frame(1), SimpleNamespace(usable=False, state=CameraState.UNDEREXPOSED, reasons=()))
    assert fixed.detections == []


def test_every_start_of_the_program_can_be_told_apart(view):
    view.show(frame(3), HEALTH, pipeline(), now=100.8, skipped=0)
    started = datetime.fromisoformat(shown(view)["started_at"])
    assert abs((datetime.now(timezone.utc) - started).total_seconds()) < 60


def test_live_pictures_are_not_left_behind(tmp_path):
    view = ReplayView(tmp_path / "v.json", "PHONE", "Phone camera", "secret-address", True, live=True)
    view.show(frame(3), HEALTH, pipeline(), now=100.8, skipped=0)
    data = shown(view)
    assert (data["input"], data["video"]) == ("live", "live camera")
    assert "secret" not in view.path.read_text()
    view.close()
    assert list(tmp_path.iterdir()) == []


def test_a_long_live_view_keeps_counting(view):
    for _ in range(3100):
        view._delays.append(1.0)
    view.show(frame(3), HEALTH, pipeline(), now=100.8, skipped=0)
    assert len(view._delays) <= 3000
    assert shown(view)["totals"]["analysed"] == 1
