import json
from datetime import timedelta

import pytest

from avyukt_backend.schemas import SensorReading
from avyukt_edge.mock_bmp280 import main, mock_reading
from avyukt_edge.sensors import SensorFile, write_reading
from test_node import START


@pytest.mark.parametrize("fault, status", [
    (None, "OK"), ("stale", "STALE"), ("implausible", "IMPLAUSIBLE"),
])
def test_mock_values_travel_through_the_real_reader(tmp_path, fault, status):
    path = tmp_path / "bmp.json"
    write_reading(path, mock_reading(START, fault))
    reading = SensorFile(path).read(START)
    assert reading["status"] == status
    assert reading["simulated"] is True
    SensorReading.model_validate(reading)


def test_real_readings_are_not_called_simulated(tmp_path):
    path = tmp_path / "bmp.json"
    reading = mock_reading(START, None)
    del reading["simulated"]
    write_reading(path, reading)
    assert SensorFile(path).read(START)["simulated"] is False


def test_values_change_slowly_and_stay_plausible():
    values = [mock_reading(START + timedelta(minutes=m), None) for m in range(0, 1440, 10)]
    temperatures = [v["temperature_c"] for v in values]
    assert max(temperatures) - min(temperatures) > 1
    assert all(abs(a - b) < 1 for a, b in zip(temperatures, temperatures[1:], strict=False))


def test_command_line_writes_a_complete_file(tmp_path):
    path = tmp_path / "bmp.json"
    assert main(["--output", str(path), "--count", "2", "--interval", "0.01"]) == 0
    assert json.loads(path.read_text())["sensor_id"] == "MOCK-BMP280"
    assert list(tmp_path.iterdir()) == [path]  # no temporary files left behind
