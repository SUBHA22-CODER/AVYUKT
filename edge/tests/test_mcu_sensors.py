"""Sensor messages from the microcontroller, without the hardware."""

import json
import logging
import struct
from datetime import datetime, timedelta, timezone

import pytest

from avyukt_backend.schemas import Heartbeat
from avyukt_edge.mcu_sensors import BadMessage, SensorLink, decode
from avyukt_edge.sensors import SensorFile
from test_node import START

# The worked example in the BMP280 datasheet, section 3.12.
CALIBRATION = struct.pack("<HhhHhhhhhhhh", 27504, 26435, -1000, 36477, -10685,
                          3024, 2855, 140, -7, 15500, -14600, 6000).hex()
DATA = ((415148 << 4).to_bytes(3, "big") + (519888 << 4).to_bytes(3, "big")).hex()
BMP = f"76:58:{CALIBRATION}:{DATA}"
LIGHT = "23:0190"  # 400 counts


def message(bmp=BMP, light=LIGHT, uptime=5000, version=1):
    return f"{version};{uptime};{bmp};{light}"


def test_datasheet_example_gives_the_datasheet_answer():
    uptime, bmp, light = decode(message())
    assert uptime == 5000
    assert bmp["temperature_c"] == pytest.approx(25.08, abs=0.01)
    assert bmp["pressure_hpa"] == pytest.approx(1006.53, abs=0.01)
    assert light["illuminance_lx"] == pytest.approx(333.3, abs=0.1)


@pytest.mark.parametrize("bad", [
    None, 7, "", "hello", "1;5;-", message(version=2), message(uptime="x"), message(uptime=-1),
    message(bmp="76:58:00:00"), message(bmp=f"76:58:{'zz' * 24}:{DATA}"), message(light="23:01"),
    message() + ";more", "1" * 5000,
])
def test_damaged_messages_are_refused(bad):
    with pytest.raises(BadMessage):
        decode(bad)


@pytest.mark.parametrize("bmp", [
    "-",                                           # nothing answered
    "76:58:wait",                                  # just switched on
    f"76:60:{CALIBRATION}:{DATA}",                 # a different chip
    f"40:58:{CALIBRATION}:{DATA}",                 # not an address it can have
    f"76:58:{'00' * 24}:{DATA}",                   # bus fault
    f"76:58:{'ff' * 24}:{DATA}",
    f"76:58:{CALIBRATION}:800000800000",           # no measurement made
    f"76:58:{CALIBRATION}:{'ff' * 6}",
])
def test_no_value_is_made_up_for_an_unusable_bmp280(bmp):
    _, reading, light = decode(message(bmp=bmp))
    assert "temperature_c" not in reading and "pressure_hpa" not in reading
    assert reading["problem"]
    assert light["illuminance_lx"] > 0  # the other sensor still counts


class Mcu:
    """Stands in for Bridge.call."""

    def __init__(self, *answers):
        self.answers = list(answers)

    def __call__(self):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def link(tmp_path, *answers):
    path = tmp_path / "sensors.json"
    return SensorLink(Mcu(*answers), path), SensorFile(path)


def test_readings_reach_the_node_file(tmp_path):
    sensors, file = link(tmp_path, message())
    assert sensors.poll(START)
    assert file.read(START)["status"] == "OK"
    assert file.read(START)["simulated"] is False
    light = file.read_light(START)
    assert light["status"] == "OK" and light["sensor_id"] == "BH1750"


def test_a_lost_bmp280_is_unavailable_at_once_and_returns(tmp_path):
    sensors, file = link(tmp_path, message(), message(bmp="-"), message())
    seen = []
    for step in range(3):
        sensors.poll(START + timedelta(seconds=5 * step))
        seen.append(file.read(START + timedelta(seconds=5 * step))["status"])
    assert seen == ["OK", "UNAVAILABLE", "OK"]


def test_a_light_sensor_is_reported_only_after_it_was_found(tmp_path):
    sensors, file = link(tmp_path, message(light="-"), message(), message(light="-"))
    sensors.poll(START)
    assert file.read_light(START) is None  # never fitted, so not a fault
    sensors.poll(START)
    assert file.read_light(START)["status"] == "OK"
    sensors.poll(START)
    lost = file.read_light(START)
    assert lost["status"] == "UNAVAILABLE" and lost["illuminance_lx"] is None


@pytest.mark.parametrize("fault", [TimeoutError("no answer"), "rubbish", RuntimeError("bridge")])
def test_a_silent_or_confused_mcu_lets_the_reading_grow_old(tmp_path, fault, caplog):
    sensors, file = link(tmp_path, message(), fault, fault, message())
    sensors.poll(START)
    with caplog.at_level(logging.INFO):
        assert not sensors.poll(START)
        assert not sensors.poll(START)
    assert len(caplog.records) == 1  # said once, not every five seconds
    assert file.read(START)["timestamp"] == START.isoformat()
    later = START + timedelta(seconds=300)
    assert file.read(later)["status"] == "STALE"
    assert file.read_light(later)["status"] == "STALE"
    assert sensors.poll(later) and file.read(later)["status"] == "OK"


def test_a_file_that_cannot_be_written_does_not_stop_the_program(tmp_path):
    sensors = SensorLink(Mcu(message()), tmp_path / "missing" / "sensors.json")
    assert not sensors.poll(START)


def test_an_mcu_restart_is_logged(tmp_path, caplog):
    sensors, _ = link(tmp_path, message(uptime=90_000), message(uptime=1_000))
    with caplog.at_level(logging.WARNING):
        sensors.poll(START)
        sensors.poll(START)
    assert "restarted" in caplog.text


@pytest.mark.parametrize("light, status", [
    ({"illuminance_lx": 120.0}, "OK"), ({"illuminance_lx": -1}, "IMPLAUSIBLE"),
    ({"illuminance_lx": 1e9}, "IMPLAUSIBLE"), ({"illuminance_lx": float("nan")}, "IMPLAUSIBLE"),
    ({"illuminance_lx": "x"}, "UNAVAILABLE"), ({}, "UNAVAILABLE"), ("broken", "UNAVAILABLE"),
])
def test_light_values_are_checked_when_read(tmp_path, light, status):
    path = tmp_path / "s.json"
    if isinstance(light, dict):
        light = {"sensor_id": "BH1750", "timestamp": START.isoformat()} | light
    path.write_text(json.dumps({"light": light}))
    reading = SensorFile(path).read_light(START)
    assert reading["status"] == status
    assert (reading["illuminance_lx"] is not None) == (status == "OK")


def test_backend_accepts_what_the_edge_reads(tmp_path):
    sensors, file = link(tmp_path, message())
    sensors.poll(START)
    beat = Heartbeat.model_validate(dict(
        schema_version="2.0", node_id="B", mode="mobile", latitude=None, longitude=None,
        software_version="t", sent_at=START, camera_state="ONLINE",
        sensor=file.read(START), light_sensor=file.read_light(START)))
    assert beat.light_sensor.illuminance_lx == pytest.approx(333.3, abs=0.1)


def test_heartbeat_carries_the_sensors_and_leaves_out_what_is_not_fitted(tmp_path):
    from dataclasses import replace

    from avyukt_edge.node import Node
    from test_node import CONFIG

    class Source:
        def __getattr__(self, name):
            raise AssertionError("the camera must not be opened here")

    config = replace(CONFIG, sensor_file=tmp_path / "sensors.json",
                     queue_file=tmp_path / "queue.db")
    node = Node(config, Source(), transport=None)
    assert "light_sensor" not in node.heartbeat()  # an older backend refuses unknown fields
    now = datetime.now(timezone.utc)
    SensorLink(Mcu(message()), config.sensor_file).poll(now)
    beat = Heartbeat.model_validate(node.heartbeat())
    assert (beat.sensor.status, beat.light_sensor.status) == ("OK", "OK")
    assert not beat.sensor.simulated
