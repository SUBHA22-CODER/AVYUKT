"""The sensor check, on files a test writes. No sensor is involved."""

import json
import threading
import time
from datetime import datetime, timezone

import pytest

from avyukt_edge.check_sensors import main
from avyukt_edge.sensors import write_reading


def reading(temperature=25.0, light=100.0, **more):
    now = datetime.now(timezone.utc).isoformat()
    data = {"sensor_id": "BMP280-76", "temperature_c": temperature, "pressure_hpa": 1000.0,
            "timestamp": now} | more
    if light is not None:
        data["light"] = {"sensor_id": "BH1750-23", "illuminance_lx": light, "timestamp": now}
    return data


@pytest.fixture
def board(tmp_path):
    """Writes a new reading every 50 ms, as the board app does every 5 s."""
    path, stop = tmp_path / "sensors.json", threading.Event()

    def start(make):
        def work():
            count = 0
            while not stop.is_set():
                try:
                    write_reading(path, make(count))
                except PermissionError:
                    pass  # Windows, while the other side reads
                count += 1
                time.sleep(0.05)
        write_reading(path, make(0))
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return path

    yield start
    stop.set()


def check(path, capsys, *more):
    code = main(["--file", str(path), "--seconds", "1.5", "--every", "0.05", *more])
    return code, json.loads(capsys.readouterr().out.splitlines()[-1])


def test_changing_readings_pass_and_are_summarised(board, capsys):
    code, result = check(board(lambda n: reading(25 + n % 3 * 0.1)), capsys)
    assert code == 0
    assert result["bmp280"]["result"] == "OK" and result["bmp280"]["samples"] >= 5
    assert result["bmp280"]["temperature_c"]["min"] == 25.0
    assert result["bh1750"]["result"] == "OK"


def test_an_old_file_is_not_a_working_sensor(tmp_path, capsys):
    path = tmp_path / "sensors.json"
    write_reading(path, reading())
    code, result = check(path, capsys)
    assert code == 1 and result["bmp280"]["result"] == "TOO_FEW_SAMPLES"


def test_simulated_values_never_verify_a_sensor(board, capsys):
    code, result = check(board(lambda n: reading(simulated=True)), capsys)
    assert code == 1 and result["bmp280"]["result"] == "SIMULATED"


def test_missing_sensors_are_named(tmp_path, capsys):
    code, result = check(tmp_path / "none.json", capsys)
    assert code == 1
    assert result["bmp280"]["result"] == "NO_READING"
    assert result["bh1750"]["result"] == "NOT_FOUND"


def test_a_missing_light_sensor_does_not_hide_a_good_bmp280(board, capsys):
    code, result = check(board(lambda n: reading(light=None)), capsys)
    assert code == 1
    assert result["bmp280"]["result"] == "OK" and result["bh1750"]["result"] == "NOT_FOUND"


def test_impossible_values_fail(board, capsys):
    _, result = check(board(lambda n: reading(temperature=200)), capsys)
    assert result["bmp280"]["result"] == "FAULTS"
    assert result["bmp280"]["states"] == {"IMPLAUSIBLE": result["bmp280"]["samples"]}
