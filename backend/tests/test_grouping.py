"""Merging many reports must be fast and must give what comparing all pairs gives."""

import random
import sqlite3
import time

import pytest

from avyukt_backend.matching import MatchingConfig, _same_hazard, group_reports
from avyukt_backend.store import Store

CONFIG = MatchingConfig()


def report(rng, i, place, spread, nodes):
    kind = rng.choice(("stationary_obstruction", "visibility_degradation"))
    return {
        "event_id": f"E{i:05}", "event_type": kind, "node_id": f"N{rng.randrange(nodes)}",
        "latitude": place[0] + rng.uniform(-spread, spread),
        "longitude": (place[1] + rng.uniform(-spread, spread) + 180) % 360 - 180,
        "road_direction_deg": rng.choice((None, 0, 20, 50, 180, 350)),
        "severity": rng.choice(("LOW", "MEDIUM", "HIGH")), "visibility_class": None,
        "state": rng.choice(("CANDIDATE", "CONFIRMED")), "confidence": rng.random(),
        "first_observed_at": rng.randrange(50), "observed_at": 1, "expires_at": 2,
        "simulated": False}


def all_pairs(events):
    """The straightforward way: each report joins the first group that fits."""
    groups = []
    for event in sorted(events, key=lambda e: (e["first_observed_at"], e["event_id"])):
        for group in groups:
            if (all(event["node_id"] != other["node_id"] for other in group)
                    and _same_hazard(group[0], event, CONFIG)):
                group.append(event)
                break
        else:
            groups.append([event])
    return [(group[0]["event_id"], len(group)) for group in groups]


@pytest.mark.parametrize("place", [(22.5, 88.3), (0, 0), (-33, 180), (60, -180), (89.99, 10),
                                   (-90 + .003, 0)])
@pytest.mark.parametrize("seed", range(5))
def test_same_groups_as_comparing_all_pairs(place, seed):
    rng = random.Random(seed)
    events = [report(rng, i, place, .003, 12) for i in range(200)]
    found = group_reports(events, CONFIG)
    assert [(e["event_id"], e["reports"]) for e in found] == all_pairs(events)
    assert len(found) < len(events)


@pytest.mark.parametrize("spread, nodes", [(.004, 1), (0, 1), (.004, 400)])
def test_a_crowd_of_reports_does_not_block_the_server(spread, nodes):
    rng = random.Random(1)
    events = [report(rng, i, (22.5, 88.3), spread, nodes) for i in range(1200)]
    started = time.perf_counter()
    group_reports(events, CONFIG)
    assert time.perf_counter() - started < 0.3  # took 0.85 s before


def test_cleaning_up_does_not_read_every_event(tmp_path):
    Store(tmp_path / "t.db").close()
    db = sqlite3.connect(tmp_path / "t.db")
    for condition in (
            "WHERE state IN ('CANDIDATE', 'CONFIRMED') AND expires_at <= 1",
            "WHERE source_type = 'mobile_camera' AND node_id <> '' AND received_at < 1",
            "WHERE expires_at < 1", "ORDER BY received_at DESC LIMIT 100"):
        plan = str(db.execute(f"EXPLAIN QUERY PLAN SELECT * FROM events {condition}").fetchall())
        assert "USING" in plan and "TEMP B-TREE" not in plan, plan
    db.close()
