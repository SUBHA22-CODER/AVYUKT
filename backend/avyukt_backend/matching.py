"""Decides whether an event matters to a rider."""

import math
from dataclasses import dataclass

EARTH_RADIUS_M = 6_371_000


@dataclass(frozen=True)
class MatchingConfig:
    """Documented demonstrator values, not measured optima."""

    warning_distance_m: float = 1000.0
    # Uncertain matches alert only when close, to limit false warnings.
    uncertain_distance_m: float = 500.0
    # Phone headings are unreliable below walking-to-cycling speed.
    min_heading_speed_mps: float = 2.5
    max_accuracy_m: float = 50.0
    same_direction_deg: float = 45.0
    other_direction_deg: float = 90.0
    ahead_deg: float = 60.0
    behind_deg: float = 90.0
    min_alert_confidence: float = 0.4


@dataclass(frozen=True)
class Match:
    distance_m: float
    certainty: str  # MATCH or UNCERTAIN
    reasons: tuple[str, ...]
    alert: bool


def angle_difference(a: float, b: float) -> float:
    """Smallest angle between two headings, 0 to 180."""
    return abs((a - b + 180) % 360 - 180)


def distance_m(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360


def match(rider, event, config: MatchingConfig) -> Match | None:
    """Return how the event relates to the rider, or None if it is irrelevant.

    Straight-line distance and bearing only: there is no road map, so parallel
    roads and sharp bends cannot be told apart.
    """
    distance = distance_m(
        rider.latitude, rider.longitude, event["latitude"], event["longitude"]
    )
    # The rider may be closer than reported by up to the GPS error.
    slack = min(rider.accuracy_m, 200.0)
    if distance - slack > config.warning_distance_m:
        return None

    reasons = []
    heading = rider.heading_deg
    if rider.accuracy_m > config.max_accuracy_m:
        reasons.append("POOR_GPS_ACCURACY")
    if (
        heading is None or rider.speed_mps is None
        or rider.speed_mps < config.min_heading_speed_mps
    ):
        reasons.append("HEADING_UNRELIABLE")
    else:
        if distance > slack:
            off_course = angle_difference(heading, bearing_deg(
                rider.latitude, rider.longitude, event["latitude"], event["longitude"]
            ))
            if off_course > config.behind_deg:
                return None  # already passed
            if off_course > config.ahead_deg:
                reasons.append("NOT_CLEARLY_AHEAD")
        else:
            reasons.append("WITHIN_GPS_ERROR")
        if not event["affects_all_directions"]:
            if event["road_direction_deg"] is None:
                reasons.append("ROAD_DIRECTION_UNKNOWN")
            else:
                turned = angle_difference(heading, event["road_direction_deg"])
                if turned > config.other_direction_deg:
                    return None  # travelling the other way
                if turned > config.same_direction_deg:
                    reasons.append("DIRECTION_UNCLEAR")

    limit = config.uncertain_distance_m if reasons else config.warning_distance_m
    alert = (
        event["state"] == "CONFIRMED"
        and event["confidence"] >= config.min_alert_confidence
        and distance <= limit
    )
    return Match(distance, "UNCERTAIN" if reasons else "MATCH", tuple(reasons), alert)
