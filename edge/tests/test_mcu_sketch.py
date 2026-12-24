"""Compiles the sensor sketch for this computer against a pretend I2C bus.

This checks the sketch's logic. It is not a build for the UNO Q and says nothing
about real wiring, timing or sensors.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from avyukt_edge.mcu_sensors import decode

HERE = Path(__file__).parent
MCU = HERE.parents[1] / "mcu"
COMPILER = shutil.which("g++")
pytestmark = pytest.mark.skipif(not COMPILER, reason="needs g++")


def build(sketch, folder):
    program = folder / "sketch.exe"
    subprocess.run([COMPILER, "-std=c++17", "-Wall", "-Werror", "-I", str(HERE / "fake_arduino"),
                    "-include", "Arduino.h", "-x", "c++", str(sketch), "-o", str(program)],
                   check=True, capture_output=True, text=True, timeout=100)
    return lambda *args: subprocess.run(
        [str(program), *args], check=True, capture_output=True, text=True,
        timeout=20).stdout.splitlines()


@pytest.fixture(scope="module")
def sensors(tmp_path_factory):
    return build(MCU / "avyukt-sensors/sketch/sketch.ino", tmp_path_factory.mktemp("s"))


@pytest.fixture(scope="module")
def scanner(tmp_path_factory):
    return build(MCU / "avyukt-i2c-scanner/sketch/sketch.ino", tmp_path_factory.mktemp("c"))


@pytest.mark.parametrize("bmp, light", [("76", "23"), ("77", "5c")])
def test_both_sensors_are_read_at_either_address(sensors, bmp, light):
    first, second = sensors(f"bmp={bmp}", f"light={light}")
    assert "wait" in first  # the BMP280 is asleep until it has been set up
    _, reading, lux = decode(second)
    assert reading["temperature_c"] == pytest.approx(25.08, abs=0.01)
    assert reading["pressure_hpa"] == pytest.approx(1006.53, abs=0.01)
    assert lux["illuminance_lx"] == pytest.approx(333.3, abs=0.1)


def test_an_empty_bus_is_reported_as_empty(sensors):
    for line in sensors():
        _, reading, lux = decode(line)
        assert reading["problem"] and lux["problem"]


def test_another_chip_is_named_and_not_configured(sensors):
    for line in sensors("bmp=76", "id=60"):
        assert ";76:60:other;" in line
        assert "0x60" in decode(line)[1]["problem"]


def test_scanner_scans_once_and_counts(scanner):
    lines = scanner("bmp=76", "light=23")
    assert [x for x in lines if x.startswith("Found")] == [
        "Found device at 0x23", "Found device at 0x76"]
    assert lines[-1] == "Scan finished. Devices found: 2"
    assert scanner()[-1] == "Scan finished. Devices found: 0"
