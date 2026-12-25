"""The board's sensor readings on their way to the dashboard."""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from board_sensors import BoardSensors, addresses  # noqa: E402


def row(age_s=0, **changes):
    then = (datetime.now(timezone.utc) - timedelta(seconds=age_s)).isoformat()
    return json.dumps({"sensor_id": "BMP280", "timestamp": then, "temperature_c": 25.0,
                       "pressure_hpa": 1015.0, "light": {
                           "sensor_id": "BH1750", "timestamp": then, "illuminance_lx": 108.3}}
                      | changes)


@pytest.fixture
def sensors(tmp_path):
    return BoardSensors({"board": "arduino@10.0.0.6", "host_key": "10.9.9.6"}, tmp_path)


def shown(sensors):
    return json.loads(sensors.output.read_text())


def test_fresh_readings_are_shown(sensors):
    sensors.take(row())
    data = shown(sensors)
    assert data["board"] == "CONNECTED"
    assert (data["sensor"]["status"], data["sensor"]["temperature_c"]) == ("OK", 25.0)
    assert (data["light"]["status"], data["light"]["illuminance_lx"]) == ("OK", 108.3)


def test_old_readings_are_not_shown_as_current(sensors):
    sensors.take(row(age_s=60))
    data = shown(sensors)
    assert (data["sensor"]["status"], data["sensor"]["temperature_c"]) == ("STALE", None)
    assert data["light"]["illuminance_lx"] is None


def test_garbage_and_a_lost_board_leave_no_values(sensors):
    sensors.take(row())
    sensors.take("cat: no such file")
    assert shown(sensors)["sensor"]["status"] == "UNAVAILABLE"
    sensors.take(row())
    sensors.lost()
    assert shown(sensors) == {"board": "NOT_REACHABLE", "sensor": None, "light": None}


def test_the_board_must_prove_who_it_is(sensors):
    command = " ".join(sensors.command("arduino@10.0.0.6"))
    assert "StrictHostKeyChecking=yes" in command and "HostKeyAlias=10.9.9.6" in command
    assert "BatchMode=yes" in command  # never asks for a password


def test_after_a_change_of_network_the_same_last_number_is_tried():
    assert addresses("arduino@10.0.0.6", "10.5.5.20") == ["arduino@10.0.0.6", "arduino@10.5.5.6"]
    assert addresses("arduino@10.0.0.6", "10.0.0.20") == ["arduino@10.0.0.6"]
    assert addresses("arduino@board.local", None) == ["arduino@board.local"]


def test_the_ssh_of_git_is_preferred(tmp_path, monkeypatch):
    # The one of Windows refuses a key file that another account may read.
    import board_sensors
    (tmp_path / "cmd").mkdir()
    (tmp_path / "usr" / "bin").mkdir(parents=True)
    git, ssh = tmp_path / "cmd" / "git.exe", tmp_path / "usr" / "bin" / "ssh.exe"
    ssh.write_text("")
    monkeypatch.setattr(board_sensors.shutil, "which", lambda name: str(git))
    assert board_sensors.ssh_program() == str(ssh)
    monkeypatch.setattr(board_sensors.shutil, "which", lambda name: None)
    assert board_sensors.ssh_program() == "ssh"
