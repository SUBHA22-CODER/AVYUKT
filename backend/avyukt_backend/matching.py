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
    # Reports from different nodes this close together describe one hazard.
    same_obstruction_m: float = 30.0
    same_visibility_m: float = 300.0


@dataclass(frozen=True)
class Match:
    distance_m: float
    bearing_deg: float  # from the rider to the hazard, in degrees from north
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


def _same_hazard(a, b, config) -> bool:
    if a["event_type"] != b["event_type"]:
        return False
    if (a["road_direction_deg"] is None) != (b["road_direction_deg"] is None):
        return False
    if a["road_direction_deg"] is not None and angle_difference(
            a["road_direction_deg"], b["road_direction_deg"]) > config.same_direction_deg:
        return False
    limit = (config.same_visibility_m if a["event_type"] == "visibility_degradation"
             else config.same_obstruction_m)
    return distance_m(a["latitude"], a["longitude"], b["latitude"], b["longitude"]) <= limit


_SEVERITIES = ("LOW", "MEDIUM", "HIGH")


def _cells(events, config):
    """Returns a function that gives the map cell of an event. A cell is at least as
    wide as the distance within which two reports can be one hazard."""
    widest = max((abs(e["latitude"]) for e in events), default=0)
    narrow = math.cos(math.radians(min(widest, 90)))
    steps = {}
    for kind, limit in (("visibility_degradation", config.same_visibility_m),
                        ("stationary_obstruction", config.same_obstruction_m)):
        height = limit / 111_000  # degrees; a little more than the limit
        # Near a pole all longitudes are close together, so one column is enough.
        columns = max(1, int(360 * narrow / height / 1.01)) if narrow > 0.01 else 1
        steps[kind] = height, columns

    def cell(event):
        height, columns = steps[event["event_type"]]
        return (event["event_type"], math.floor(event["latitude"] / height),
                int((event["longitude"] + 180) / 360 * columns) % columns, columns)
    return cell


def group_reports(events, config: MatchingConfig) -> list[dict]:
    """Merge reports of one hazard by different nodes and count the nodes.

    The earliest report gives the id and the position, so that riders are not
    warned again each time another motorcycle passes. State and confidence come
    from the single best report, so a group never alerts unless one of its reports
    would. Whether several reports justify more has not been measured.
    """
    groups: list[list[dict]] = []
    nodes: list[set] = []  # who has reported to each group
    # Only groups in the same or a neighbouring cell can be close enough. Comparing
    # every pair took almost a second for 1,200 reports in one place.
    cells: dict[tuple, list[int]] = {}
    cell = _cells(events, config)
    for event in sorted(events, key=lambda e: (e["first_observed_at"], e["event_id"])):
        kind, row, column, columns = cell(event)
        near = {(kind, row + i, (column + j) % columns) for i in (-1, 0, 1) for j in (-1, 0, 1)}
        for index in sorted(i for key in near for i in cells.get(key, ())):
            if event["node_id"] not in nodes[index] and _same_hazard(
                    groups[index][0], event, config):
                groups[index].append(event)
                nodes[index].add(event["node_id"])
                break
        else:
            cells.setdefault((kind, row, column), []).append(len(groups))
            groups.append([event])
            nodes.append({event["node_id"]})
    merged = []
    for group in groups:
        worst = max(group, key=lambda e: _SEVERITIES.index(e["severity"]))
        best = max(group, key=lambda e: (e["state"] == "CONFIRMED", e["confidence"]))
        merged.append(group[0] | {
            "reports": len(group),
            "severity": worst["severity"], "visibility_class": worst["visibility_class"],
            "state": best["state"], "confidence": best["confidence"],
            "observed_at": max(e["observed_at"] for e in group),
            "expires_at": max(e["expires_at"] for e in group),
            "simulated": any(e["simulated"] for e in group),
        })
    return merged


def match(rider, event, config: MatchingConfig) -> Match | None:
    """Return how the event relates to the rider, or None if it is irrelevant.

    Straight-line distance and bearing only: there is no road map, so parallel
    roads and sharp bends cannot be told apart.
    """
    distance = distance_m(
        rider.latitude, rider.longitude, event["latitude"], event["longitude"]
    )
    # Either position may be wrong by up to its stated accuracy.
    slack = min(rider.accuracy_m + (event.get("location_accuracy_m") or 0.0), 200.0)
    if distance - slack > config.warning_distance_m:
        return None

    bearing = bearing_deg(
        rider.latitude, rider.longitude, event["latitude"], event["longitude"])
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
            off_course = angle_difference(heading, bearing)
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
    return Match(distance, bearing, "UNCERTAIN" if reasons else "MATCH", tuple(reasons), alert)
