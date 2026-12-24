"""The board app, run as the board would run it but with a pretend Bridge."""

import json
import subprocess
import sys

from make_sensor_app import main

FAKE = '''
class Bridge:
    @staticmethod
    def call(name, timeout):
        assert name == "avyukt_sensors"
        return "1;5000;-;23:0190"
class App:
    @staticmethod
    def run(user_loop):
        user_loop()
'''


def test_the_app_is_complete_and_needs_only_the_standard_library(tmp_path):
    app = tmp_path / "app"
    assert main(["--output", str(app)]) == 0
    fake = app / "python" / "arduino"
    fake.mkdir()
    (fake / "app_utils.py").write_text(FAKE)
    code = app / "python" / "main.py"
    code.write_text(code.read_text(encoding="utf-8").replace("INTERVAL_S = 5", "INTERVAL_S = 0"))
    # -S leaves out installed packages, as in the app's container.
    subprocess.run([sys.executable, "-S", str(code)], check=True, timeout=30, cwd=tmp_path)
    data = json.loads((app / "data" / "sensors.json").read_text())
    assert data["light"]["illuminance_lx"] == 333.3
    assert "temperature_c" not in data


def test_an_existing_folder_is_left_alone(tmp_path):
    (tmp_path / "mine.txt").write_text("keep")
    assert main(["--output", str(tmp_path)]) == 1
    assert [p.name for p in tmp_path.iterdir()] == ["mine.txt"]
