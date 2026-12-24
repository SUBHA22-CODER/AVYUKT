"""What the node says about its own speed and load."""

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from avyukt_edge.node import Node
from avyukt_edge.workload import Workload, chip_temperature

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "backend")]
from avyukt_backend.schemas import Heartbeat  # noqa: E402


def test_rate_and_delay_are_measured_over_the_last_ten_seconds():
    work = Workload()
    for i in range(101):  # 20 s at 5 a second, each finished 0.3 s after it arrived
        work.finished(now=100 + i / 5, arrived=99.7 + i / 5)
    assert work.rate(120) == pytest.approx(5, abs=0.2)
    assert work.delay_ms(120) == pytest.approx(300, abs=1)


def test_a_stopped_camera_does_not_keep_its_old_rate():
    work = Workload()
    for i in range(50):
        work.finished(100 + i / 5, 100 + i / 5)
    assert work.rate(115) < 3
    assert (work.rate(200), work.delay_ms(200)) == (0.0, None)


def test_nothing_is_claimed_before_the_first_picture():
    assert (Workload().rate(5), Workload().delay_ms(5)) == (None, None)


def test_the_first_seconds_are_not_reported_as_slow():
    work = Workload()
    for i in range(11):
        work.finished(100 + i / 5, 100 + i / 5)
    assert work.rate(102) == pytest.approx(5, abs=0.6)


def test_chip_temperature_is_the_hottest_zone_or_unknown(tmp_path):
    assert chip_temperature(tmp_path) is None
    for number, value in enumerate(("41200", "56700", "broken")):
        zone = tmp_path / f"thermal_zone{number}"
        zone.mkdir()
        (zone / "temp").write_text(value)
    assert chip_temperature(tmp_path) == 56.7


def test_heartbeat_carries_the_measurements(tmp_path, monkeypatch):
    from test_node import CONFIG

    from avyukt_edge import node as module

    node = Node(replace(CONFIG, queue_file=tmp_path / "q.db"), object(), transport=None)
    monkeypatch.setattr(module, "chip_temperature", lambda: None)
    beat = node.heartbeat()
    assert "chip_temperature_c" not in beat  # unknown, so nothing is said
    assert (beat["analysed_fps"], beat["result_delay_ms"], beat["objects"]) == (None, None, {})
    monkeypatch.setattr(module, "chip_temperature", lambda: 51.5)
    node._pipeline.sightings = [(SimpleNamespace(label=n), None) for n in ("car", "car", "person")]
    beat = Heartbeat.model_validate(node.heartbeat())
    assert (beat.chip_temperature_c, beat.objects) == (51.5, {"car": 2, "person": 1})
    assert beat.skipped_frames == 0


def test_the_machine_is_read_from_the_hardware_not_assumed(tmp_path):
    from avyukt_edge.workload import machine_name

    model = tmp_path / "model"
    assert "UNO Q" not in machine_name(model)  # a laptop has no such file
    model.write_bytes(b"Arduino SA,Imola\0")
    assert machine_name(model) == "Arduino UNO Q"
    model.write_bytes(b"Another Board\0")
    assert machine_name(model) == "Another Board"


@pytest.mark.parametrize("source, expected", [("file", "recorded"), ("stream", "live")])
def test_a_replayed_file_is_never_reported_as_live(tmp_path, source, expected):
    from test_node import CONFIG

    from avyukt_edge.camera import NetworkStreamSource, VideoFileSource

    camera = (VideoFileSource("ride.mp4", realtime=True, loop=True) if source == "file"
              else NetworkStreamSource("http://127.0.0.1:9/video"))
    node = Node(replace(CONFIG, queue_file=tmp_path / "q.db"), camera, transport=None)
    beat = Heartbeat.model_validate(node.heartbeat())
    assert beat.input == expected and beat.machine
