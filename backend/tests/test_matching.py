from types import SimpleNamespace

import pytest

from avyukt_backend.matching import (
    MatchingConfig, angle_difference, bearing_deg, distance_m, match,
)

HAZARD = {"latitude": 22.57, "longitude": 88.36, "road_direction_deg": 180.0,
          "affects_all_directions": False, "confidence": 0.8, "state": "CONFIRMED"}


def check(hazard=None, north_m=600, **rider):
    rider = {"latitude": 22.57 + north_m / 111_195, "longitude": 88.36,
             "accuracy_m": 10.0, "heading_deg": 180.0, "speed_mps": 12.0} | rider
    return match(SimpleNamespace(**rider), HAZARD | (hazard or {}), MatchingConfig())


@pytest.mark.parametrize("a, b, expected", [
    (0, 0, 0), (350, 10, 20), (10, 350, 20), (0, 180, 180), (90, 270, 180), (359, 0, 1),
])
def test_angle_difference_wraps(a, b, expected):
    assert angle_difference(a, b) == expected


def test_distance_and_bearing():
    assert distance_m(0, 0, 1, 0) == pytest.approx(111_195, rel=1e-3)
    assert bearing_deg(0, 0, 0, 1) == pytest.approx(90)
    assert bearing_deg(1, 0, 0, 0) == pytest.approx(180)


def test_same_direction_and_ahead_alerts():
    result = check()
    assert (result.certainty, result.alert) == ("MATCH", True)
    assert result.distance_m == pytest.approx(600, abs=2)


@pytest.mark.parametrize("why, options", [
    ("opposite direction", {"north_m": -600, "heading_deg": 0.0}),
    ("already passed", {"north_m": -600}),
    ("too far", {"north_m": 1200}),
])
def test_irrelevant_events_are_dropped(why, options):
    assert check(**options) is None


def test_all_direction_hazard_still_has_to_be_ahead():
    fog = {"affects_all_directions": True, "road_direction_deg": None}
    assert check(fog, north_m=-600, heading_deg=0.0).certainty == "MATCH"
    assert check(fog, north_m=600, heading_deg=0.0) is None


@pytest.mark.parametrize("reason, options", [
    ("HEADING_UNRELIABLE", {"speed_mps": 1.0}),
    ("HEADING_UNRELIABLE", {"heading_deg": None}),
    ("POOR_GPS_ACCURACY", {"accuracy_m": 80.0}),
    ("DIRECTION_UNCLEAR", {"heading_deg": 235.0}),
    ("ROAD_DIRECTION_UNKNOWN", {"hazard": {"road_direction_deg": None}}),
])
def test_uncertain_matches_alert_only_when_close(reason, options):
    far, near = check(**options), check(north_m=400, **options)
    assert reason in far.reasons
    assert (far.certainty, far.alert, near.alert) == ("UNCERTAIN", False, True)


@pytest.mark.parametrize("change", [{"state": "CANDIDATE"}, {"confidence": 0.2}])
def test_weak_events_are_shown_but_do_not_alert(change):
    assert check(change).alert is False


def test_position_within_gps_error_is_uncertain():
    assert "WITHIN_GPS_ERROR" in check(north_m=5).reasons
