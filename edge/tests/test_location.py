import json
from datetime import datetime, timedelta, timezone

import pytest

from avyukt_edge.location import LocationFile, Odometer, RecordedLocation, position_ahead

NOW = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
FIX = {"latitude": 22.5, "longitude": 88.3, "accuracy_m": 6, "speed_mps": 14,
       "heading_deg": 90, "timestamp": NOW.isoformat()}


def write(path, **changes):
    path.write_text(json.dumps(FIX | changes))
    return LocationFile(path)


def test_fresh_fix_is_read(tmp_path):
    fix = write(tmp_path / "l.json").read(NOW, 0)
    assert (fix.latitude, fix.speed_mps, fix.heading_deg) == (22.5, 14, 90)


@pytest.mark.parametrize("changes", [
    {"timestamp": (NOW - timedelta(seconds=5)).isoformat()},
    {"timestamp": (NOW + timedelta(seconds=30)).isoformat()},
    {"timestamp": "2026-12-24T06:00:00"}, {"latitude": 95}, {"latitude": None},
    {"accuracy_m": 0}, {"accuracy_m": 500}, {"longitude": float("nan")},
])
def test_old_or_impossible_fixes_are_ignored(tmp_path, changes):
    assert write(tmp_path / "l.json", **changes).read(NOW, 0) is None


@pytest.mark.parametrize("changes", [{"speed_mps": None}, {"speed_mps": -1}, {"speed_mps": 200}])
def test_bad_speed_keeps_the_position(tmp_path, changes):
    fix = write(tmp_path / "l.json", **changes).read(NOW, 0)
    assert fix.latitude == 22.5 and fix.speed_mps is None


def test_missing_or_broken_file_is_no_fix(tmp_path):
    assert LocationFile(tmp_path / "none").read(NOW, 0) is None
    (tmp_path / "bad").write_text("{")
    assert LocationFile(tmp_path / "bad").read(NOW, 0) is None


def test_recorded_location_follows_the_clip(tmp_path):
    path = tmp_path / "ride.json"
    rows = [{k: v for k, v in FIX.items() if k != "timestamp"} | {"t": t, "speed_mps": 10 + t}
            for t in range(5)]
    path.write_text(json.dumps(rows))
    ride = RecordedLocation(path)
    assert ride.read(NOW, 100.0).speed_mps == 10  # the first call is the start of the clip
    assert ride.read(NOW, 102.4).speed_mps == 12
    assert ride.read(NOW, 120.0) is None
    ride.restart()
    assert ride.read(NOW, 300.0).speed_mps == 10


def test_odometer_adds_up_and_starts_again_after_a_gap():
    odometer = Odometer()
    assert odometer.update(10, 0) == 0
    assert odometer.update(12, 1) == pytest.approx(11)
    assert odometer.update(None, 2) is None
    assert odometer.update(10, 3) == 0
    assert odometer.update(10, 20) == 0  # too long without a frame to guess


def test_position_ahead():
    lat, lon = position_ahead(0, 0, 90, 111_195)
    assert (lat, lon) == (pytest.approx(0, abs=1e-6), pytest.approx(1, abs=0.01))
    lat, lon = position_ahead(22.5, 88.3, 0, 100)
    assert (lat - 22.5) * 111_195 == pytest.approx(100, abs=1) and lon == pytest.approx(88.3)
