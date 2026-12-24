"""The footage report, on small drawn clips. The detector is a stand-in."""

import csv
import json
import struct

import cv2
import numpy as np
import pytest

from avyukt_edge.detection import Detection
from run_demo import ROOT
from validate_footage import (
    find_damage, main, read_labels, score_obstructions, score_visibility)


class SeesOneCar:
    version = "stand-in"

    def detect(self, image):
        height, width = image.shape[:2]
        return [Detection("car", 0.8, (0.4 * width, 0.5 * height, 0.6 * width, 0.8 * height))]


def clip(path, seconds=3.0, fps=10, size=(320, 240)):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    assert writer.isOpened()
    noise = np.random.default_rng(1)
    for _ in range(int(seconds * fps)):
        image = noise.integers(60, 200, (size[1] // 8, size[0] // 8, 3), np.uint8)
        writer.write(cv2.resize(image, size))
    writer.release()
    return path


def run(tmp_path, *videos, extra=(), detector=None):
    code = main([*map(str, videos), "--reports", str(tmp_path / "reports"),
                 "--output", str(tmp_path / "out"), *extra], detector or SeesOneCar())
    metrics = json.loads((tmp_path / "reports" / "raw_footage_metrics.json").read_text())
    text = (tmp_path / "reports" / "raw_footage_validation.md").read_text(encoding="utf-8")
    return code, metrics, text


def frames(tmp_path, name):
    lines = (tmp_path / "out" / f"{name}-frames.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines]


def box(data, *names):
    """(start, size) of a nested MP4 box."""
    start, end = 0, len(data)
    for name in names:
        while True:
            size, kind = struct.unpack_from(">I4s", data, start)
            if kind == name:
                break
            start += size
            assert start < end, name
        found, end = (start, size), start + size
        start += 8
    return found


def test_a_clip_gives_all_results_and_stays_unchanged(tmp_path):
    video = clip(tmp_path / "ride.mp4")
    before = video.read_bytes()
    code, metrics, text = run(tmp_path, video)
    assert code == 0 and video.read_bytes() == before
    [one] = metrics["videos"]
    assert one["status"] == "PROCESSED" and one["frames_analysed"] == 15
    log = frames(tmp_path, "ride")
    assert [f["t"] for f in log] == sorted(f["t"] for f in log)
    assert log[-1]["detections"][0]["label"] == "car"
    annotated = cv2.VideoCapture(str(tmp_path / "out" / "ride-annotated.mp4"))
    assert int(annotated.get(cv2.CAP_PROP_FRAME_COUNT)) == 15
    annotated.release()
    assert "offline replay" in text.lower() and str(tmp_path) not in text


def test_nothing_is_called_accurate_without_labels(tmp_path):
    _, metrics, text = run(tmp_path, clip(tmp_path / "a.mp4"))
    assert metrics["ground_truth"] is None
    assert "precision" not in json.dumps(metrics)
    assert "not measured" in text.lower()
    assert text.count("NOT TESTED") >= 9  # no scenario was labelled


def test_a_moving_camera_without_speed_says_why_nothing_was_found(tmp_path):
    _, metrics, text = run(tmp_path, clip(tmp_path / "a.mp4"))
    assert metrics["videos"][0]["motion_reasons"] == {"NO_SPEED": 15}
    assert "speed" in text


def test_a_fixed_camera_finds_a_vehicle_that_stays(tmp_path):
    video = clip(tmp_path / "a.mp4", seconds=20, fps=5)
    labels = tmp_path / "labels.csv"
    labels.write_text("video,start_s,end_s,kind,value\na.mp4,0,20,stationary,car\n"
                      "a.mp4,0,20,scenario,parked_vehicles\n")
    _, metrics, text = run(tmp_path, video, extra=["--camera", "fixed", "--labels", str(labels)])
    [one] = metrics["videos"]
    assert one["events"]["stationary_obstruction"] == 1
    truth = metrics["ground_truth"]["obstructions"]
    assert (truth["found"], truth["missed"], truth["false"]) == (1, 0, 0)
    assert metrics["scenarios"]["parked_vehicles"]["frames"] == 100
    assert metrics["scenarios"]["shadows"] == "NOT TESTED"
    rows = list(csv.DictReader((tmp_path / "reports" / "event_timeline.csv").open()))
    assert {r["event_type"] for r in rows} == {"stationary_obstruction"}
    assert len({r["event_id"] for r in rows}) == 1


def test_phone_rotation_is_applied(tmp_path):
    video = clip(tmp_path / "upright.mp4")
    data = bytearray(video.read_bytes())
    start, _ = box(data, b"moov", b"trak", b"tkhd")
    one = 0x10000
    struct.pack_into(">9i", data, start + 8 + 40, 0, one, 0, -one, 0, 0, 0, 0, 0x40000000)
    video.write_bytes(data)
    _, metrics, _ = run(tmp_path, video)
    assert metrics["videos"][0]["size"] == [240, 320]
    assert metrics["videos"][0]["rotation_deg"] in (90, 270)


def test_uneven_frame_times_are_kept(tmp_path):
    """Phones slow down in the dark. Here the second half has half the frame rate."""
    video = clip(tmp_path / "uneven.mp4", seconds=4, fps=10)
    data = bytearray(video.read_bytes())
    path = (b"moov", b"trak", b"mdia", b"minf", b"stbl", b"stts")
    boxes = [box(data, *path[:n]) for n in range(1, 7)]
    assert boxes[0][0] > box(data, b"mdat")[0]  # so no position in the file changes
    start, size = boxes[-1]
    count, delta = struct.unpack_from(">II", data, start + 16)
    data[start + 12:start + size] = struct.pack(">5I", 2, 20, delta, count - 20, 2 * delta)
    for at, length in boxes:
        struct.pack_into(">I", data, at, length + 8)
    edit, _ = box(data, b"moov", b"trak", b"edts", b"elst")
    length_ms = struct.unpack_from(">I", data, edit + 16)[0]
    struct.pack_into(">I", data, edit + 16, length_ms * 3 // 2)  # or the end is cut off
    video.write_bytes(data)
    run(tmp_path, video)
    assert frames(tmp_path, "uneven")[-1]["t"] == pytest.approx(5.8, abs=0.3)


def test_damaged_files_are_named_and_do_not_stop_the_others(tmp_path):
    good, bad = clip(tmp_path / "good.mp4"), tmp_path / "bad.mov"
    bad.write_bytes(b"not a video" * 100)
    code, metrics, text = run(tmp_path, bad, good, tmp_path / "missing.mp4")
    status = {v["video"]: v["status"] for v in metrics["videos"]}
    assert status == {"bad.mov": "UNREADABLE", "good.mp4": "PROCESSED", "missing.mp4": "MISSING"}
    assert code == 1 and "bad.mov" in text


def test_a_clip_that_ends_too_early_is_reported(tmp_path):
    video = clip(tmp_path / "cut.avi", seconds=6)
    data = video.read_bytes()
    video.write_bytes(data[: len(data) // 2])
    code, metrics, _ = run(tmp_path, video)
    assert metrics["videos"][0]["status"] in ("INCOMPLETE", "UNREADABLE") and code == 1


def test_earlier_reports_are_kept(tmp_path):
    video = clip(tmp_path / "a.mp4")
    run(tmp_path, video)
    run(tmp_path, video)
    assert len(list((tmp_path / "reports").glob("earlier-*/raw_footage_metrics.json"))) == 1


def test_results_never_replace_the_original(tmp_path):
    video = clip(tmp_path / "a-annotated.mp4")
    before = video.read_bytes()
    clip(tmp_path / "a.mp4")
    with pytest.raises(SystemExit):
        main([str(tmp_path / "a.mp4"), "--reports", str(tmp_path / "r"),
              "--output", str(tmp_path)], SeesOneCar())
    assert video.read_bytes() == before


def test_scoring_counts_both_errors():
    truth = [("v", 10, 20, "car"), ("v", 40, 50, "truck")]
    assert score_obstructions(truth, [("v", 12), ("v", 13), ("v", 70)], {"v"}) == {
        "labelled": 2, "found": 1, "missed": 1, "false": 1, "duplicates": 1,
        "precision": 0.5, "recall": 0.5}
    # Events in a video without labels are neither right nor wrong.
    assert score_obstructions(truth, [("other", 5)], {"v"})["false"] == 0
    seen = score_visibility([("SEVERE", "SEVERE"), ("SEVERE", "UNKNOWN"), ("CLEAR", "SEVERE"),
                             ("CLEAR", "CLEAR")])
    assert seen["false_severe"] == 1 and seen["missed_severe"] == 1 and seen["frames"] == 4


@pytest.mark.parametrize("row", [
    "a.mp4,5,1,visibility,CLEAR", "a.mp4,0,1,visibility,FOGGY", "a.mp4,0,1,scenario,moon",
    "a.mp4,0,1,other,x", "a.mp4,zero,1,visibility,CLEAR",
])
def test_wrong_labels_are_refused(tmp_path, row):
    path = tmp_path / "labels.csv"
    path.write_text("video,start_s,end_s,kind,value\n" + row + "\n")
    with pytest.raises(ValueError, match="line 2"):
        read_labels(path)


def test_passenger_footage_is_kept_apart_from_mounted_footage(tmp_path):
    video = clip(tmp_path / "a.mp4")
    _, metrics, text = run(tmp_path, video, extra=["--mount", "passenger"])
    assert metrics["mount"] == "passenger" and metrics["camera_measured"] is False
    assert "says nothing about the camera on the motorcycle" in text
    profile = str(ROOT / "config" / "motorcycle_profile.yaml")
    assert main([str(video), "--reports", str(tmp_path / "reports"), "--output",
                 str(tmp_path / "out"), "--mount", "motorcycle", "--profile", profile],
                SeesOneCar()) == 0
    folder = tmp_path / "reports" / "motorcycle_mounted"
    mounted = json.loads((folder / "raw_footage_metrics.json").read_text())
    assert mounted["mount"] == "motorcycle" and mounted["camera_measured"] is False
    assert "NOT_MEASURED" in (folder / "raw_footage_validation.md").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "reports" / "raw_footage_metrics.json").read_text()) == metrics


@pytest.mark.parametrize("extra", [
    ["--mount", "motorcycle"],  # needs the profile
    ["--mount", "passenger", "--profile", "x.yaml"],  # which is not about a passenger
    ["--mount", "motorcycle", "--camera", "fixed"], ["--telemetry", "x", "--location", "y"],
])
def test_combinations_that_make_no_sense_are_refused(tmp_path, extra):
    with pytest.raises(SystemExit):
        run(tmp_path, clip(tmp_path / "a.mp4"), extra=extra)


def test_telemetry_gives_speed_and_is_described_without_positions(tmp_path):
    rows = [{"kind": "gps", "t": 7 + k, "latitude": 12.3456, "longitude": 77.6543, "accuracy_m": 4,
             "speed_mps": 14, "heading_deg": 90} for k in range(4)]
    path = tmp_path / "ride.jsonl"
    path.write_text("\n".join(map(json.dumps, rows)))
    _, metrics, text = run(tmp_path, clip(tmp_path / "a.mp4"), extra=[
        "--telemetry", str(path), "--video-starts-at", "7"])
    [one] = metrics["videos"]
    assert "NO_SPEED" not in one["motion_reasons"] and metrics["speed_available"] is True
    assert one["telemetry"]["counts"] == {"gps": 4}
    assert one["camera_motion"]["measured_share"] >= 0
    assert "MOVING" in one["decisions"]  # it keeps its size while the bike rides on
    everything = text + json.dumps(metrics) + (tmp_path / "out" / "a-frames.jsonl").read_text()
    assert "12.34" not in everything and "77.65" not in everything


def damaged(path, seconds=6):
    """A tenth of the file is wiped. The key frames are 1.2 s apart."""
    data = bytearray(clip(path, seconds=seconds).read_bytes())
    start, size = len(data) // 3, len(data) // 10
    data[start:start + size] = bytes(size)
    path.write_bytes(data)
    return path


def test_damage_is_recorded_with_its_time_and_the_rest_is_still_analysed(tmp_path):
    code, metrics, text = run(tmp_path, damaged(tmp_path / "a.mp4"))
    [one] = metrics["videos"]
    assert code == 1 and one["status"] == "INCOMPLETE" and one["original_unchanged"]
    [span] = one["damage"]
    assert 1.8 <= span["from_s"] <= 2.1 and 2.4 <= span["to_s"] <= 3.7
    assert span["frames_missing"] >= 5 and "damaged" in span["decoder"]
    times = [f["t"] for f in frames(tmp_path, "a") if "ms" in f]
    assert max(times) > 5  # it went on after the damage
    assert not [t for t in times if span["from_s"] <= t < span["to_s"]]
    marks = [f for f in frames(tmp_path, "a") if "not_analysed" in f]
    assert [m["not_analysed"]["from_s"] for m in marks] == [span["from_s"]]
    assert f"{span['from_s']:.2f} to {span['to_s']:.2f} s" in text
    annotated = cv2.VideoCapture(str(tmp_path / "out" / "a-annotated.mp4"))
    assert abs(annotated.get(cv2.CAP_PROP_FRAME_COUNT) - 30) <= 1  # its clock still fits
    annotated.release()


def test_a_healthy_file_shows_no_damage(tmp_path):
    _, metrics, text = run(tmp_path, clip(tmp_path / "My ride 1.MOV"))
    assert metrics["videos"][0]["damage"] == []
    assert metrics["videos"][0]["status"] == "PROCESSED" and "no damage found" in text


def test_doubt_lasts_until_the_next_key_frame():
    packets = [(k / 10, k % 10 == 0) for k in range(30)]
    decoded = [t for t, _ in packets if not 0.5 <= t < 0.7]
    [span] = find_damage(packets, decoded, [(0.4, "bad"), (0.7, "worse")])
    assert (span["from_s"], span["to_s"], span["frames_missing"]) == (0.4, 1.0, 2)
    assert span["decoder"] == "bad"
    # The key frame itself was hit, so only the one after it helps.
    [span] = find_damage(packets, [t for t, _ in packets], [(1.0, "bad")])
    assert (span["from_s"], span["to_s"], span["frames_missing"]) == (1.0, 2.0, 0)
    # Nothing comes after it.
    [span] = find_damage(packets, [t for t, _ in packets if t < 2.5], [])
    assert (span["from_s"], span["to_s"], span["frames_missing"]) == (2.5, 2.9, 5)
    assert find_damage(packets, [t for t, _ in packets], []) == []


STOPPED = "video,start_s,end_s,kind,value\na.mp4,0,3,stationary,car\n"


def test_stopped_vehicles_are_not_scored_without_speed(tmp_path):
    labels = tmp_path / "labels.csv"
    labels.write_text(STOPPED + "a.mp4,0,3,visibility,CLEAR\n")
    _, metrics, text = run(tmp_path, clip(tmp_path / "a.mp4"), extra=["--labels", str(labels)])
    assert "obstructions" not in metrics["ground_truth"]
    assert "visibility" in metrics["ground_truth"]
    assert "Stopped vehicles: NOT MEASURED" in text and "recall" not in text


def test_stopped_vehicles_are_scored_with_speed_and_labels(tmp_path):
    labels, path = tmp_path / "labels.csv", tmp_path / "gps.json"
    labels.write_text(STOPPED)
    path.write_text(json.dumps([{"t": k, "latitude": 12.3, "longitude": 77.6, "accuracy_m": 4,
                                 "speed_mps": 14, "heading_deg": 90} for k in range(4)]))
    _, metrics, _ = run(tmp_path, clip(tmp_path / "a.mp4"),
                        extra=["--labels", str(labels), "--location", str(path)])
    assert metrics["videos"][0]["speed_known_share"] == 1
    assert metrics["ground_truth"]["obstructions"]["missed"] == 1


def test_labels_that_fit_no_picture_are_named_in_the_report(tmp_path):
    labels = tmp_path / "labels.csv"
    labels.write_text("video,start_s,end_s,kind,value\nA.mp4,0,1,visibility,CLEAR\n"
                      "a.mp4,50,60,visibility,CLEAR\n")
    _, metrics, text = run(tmp_path, clip(tmp_path / "a.mp4"), extra=["--labels", str(labels)])
    assert metrics["ground_truth"] is None
    assert "A.mp4: labelled, but not in this run" in text and "50 to 60 s" in text


def test_labels_as_excel_saves_them(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_bytes("\ufeffVideo;start_s;end_s;kind;value\r\na.mp4;0;1,5;visibility;clear\r\n"
                     ";;;;\r\n".encode())
    assert read_labels(path) == [("a.mp4", 0.0, 1.5, "visibility", "CLEAR")]


@pytest.mark.parametrize("text", [
    "video,start_s,end_s,kind\na.mp4,0,1,visibility\n",  # a column is missing
    "video,start_s,end_s,kind,value\n",  # no labels at all
    "video,start_s,end_s,kind,value\na.mp4,0,inf,visibility,CLEAR\n",
    "video,start_s,end_s,kind,value\n,0,1,visibility,CLEAR\n",
    "video,start_s,end_s,kind,value\na.mp4,0,5,visibility,CLEAR\na.mp4,4,9,visibility,SEVERE\n",
    "video,start_s,end_s,kind,value\na.mp4,0,5,stationary,none\na.mp4,4,9,stationary,car\n",
])
def test_labels_that_contradict_or_say_nothing_are_refused(tmp_path, text):
    path = tmp_path / "labels.csv"
    path.write_text(text)
    with pytest.raises(ValueError, match="labels"):
        read_labels(path)


@pytest.mark.parametrize("extra", [
    ["--telemetry", "gone.jsonl", "--video-starts-at", "0"], ["--location", "gone.json"],
    ["--labels", "gone.csv"], ["--height", "9"], ["--fps", "nan"],
    ["--camera", "fixed", "--reference", "gone.json"],
])
def test_wrong_arguments_leave_earlier_reports_alone(tmp_path, extra):
    video = clip(tmp_path / "a.mp4")
    run(tmp_path, video)
    with pytest.raises(SystemExit) as stop:
        run(tmp_path, video, extra=extra)
    assert stop.value.code == 2
    assert not list((tmp_path / "reports").glob("earlier-*"))


GPSLOGGER = ("time,lat,lon,elevation,accuracy,bearing,speed,satellites,provider\n"
             "2027-01-10T05:30:01Z,12.3456,77.6543,900,4.0,90.0,14.0,9,gps\n"
             "2027-01-10T05:30:02Z,12.3456,77.6543,900,4.0,,,9,gps\n"
             "2027-01-10T05:30:03Z,12.3456,77.6543,900,4.0,90.0,14.0,9,gps\n")


def test_gpslogger_file_is_matched_by_the_clock_and_nothing_is_made_up(tmp_path):
    path = tmp_path / "20270110.csv"
    path.write_text(GPSLOGGER)
    _, metrics, text = run(tmp_path, clip(tmp_path / "a.mp4"), extra=[
        "--telemetry", str(path), "--video-starts-at", "2027-01-10T11:00:01+05:30"])
    [one] = metrics["videos"]
    assert one["telemetry"]["counts"] == {"gps": 3} and one["telemetry"]["speed_rows"] == 2
    assert one["speed_known_share"] == pytest.approx(2 / 3, abs=0.01)
    assert "12.34" not in text + json.dumps(metrics)


@pytest.mark.parametrize("start", [None, "2027-01-10T11:00:01", "nan", "soon"])
def test_the_start_of_the_video_is_never_guessed(tmp_path, start):
    path = tmp_path / "ride.csv"
    path.write_text(GPSLOGGER)
    extra = ["--telemetry", str(path)] + (["--video-starts-at", start] if start else [])
    with pytest.raises(SystemExit):
        run(tmp_path, clip(tmp_path / "a.mp4"), extra=extra)


def test_telemetry_of_another_time_is_reported(tmp_path):
    path = tmp_path / "ride.csv"
    path.write_text(GPSLOGGER)
    _, metrics, text = run(tmp_path, clip(tmp_path / "a.mp4"), extra=[
        "--telemetry", str(path), "--video-starts-at", "2027-01-10T09:00:00Z"])
    assert metrics["speed_available"] is False
    assert "speed is known for 0%" in text
