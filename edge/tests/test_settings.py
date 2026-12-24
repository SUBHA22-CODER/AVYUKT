"""Node settings, event format 2.0 on the node, and the split between node modes."""

import json
import uuid

import pytest

from avyukt_backend.schemas import EventIn, severity_of_old_event
from avyukt_edge.events import EventLedger, severity
from avyukt_edge.node import NodeConfig, Pipeline
from test_node import CONFIG, OBSTRUCTION, START, Play

MOBILE = {"node_id": "BIKE-01", "mode": "mobile", "camera_id": "phone-1",
          "backend_url": "http://x"}


def load(tmp_path, data):
    path = tmp_path / "node.json"
    path.write_text(json.dumps(data))
    return NodeConfig.load(path)


def test_mobile_node_needs_no_position(tmp_path):
    config = load(tmp_path, MOBILE)
    assert (config.mode, config.camera_id, config.latitude) == ("mobile", "phone-1", None)


@pytest.mark.parametrize("extra", [
    {"latitude": 22.5, "longitude": 88.3}, {"road_direction_deg": 180},
    {"lane_polygon": [[0, 0], [1, 0], [1, 1]]}, {"visibility_reference": "ref.json"},
])
def test_mobile_node_refuses_fixed_camera_settings(tmp_path, extra):
    with pytest.raises(ValueError, match="fixed camera"):
        load(tmp_path, MOBILE | extra)


def test_roadside_pipeline_refuses_to_run_on_a_mobile_node(tmp_path):
    """It misses stopped cars and reports moving ones; see docs/AUDIT_REPORT.md."""
    with pytest.raises(ValueError, match="fixed camera"):
        Pipeline(load(tmp_path, MOBILE), print)


@pytest.mark.parametrize("bad", [
    {"mode": "flying"}, {"mode": "roadside"}, {"node_id": "has space"}, {"node_id": ""},
    {"camera_id": "a/b"}, {"backend_url": "ftp://x"}, {"sample_fps": 0}, {"sample_fps": 31},
    {"sample_fps": "5"}, {"simulated": "yes"},
])
def test_bad_settings_are_refused(tmp_path, bad):
    with pytest.raises((ValueError, TypeError)):
        load(tmp_path, MOBILE | bad)


def test_example_settings_are_valid():
    from pathlib import Path
    folder = Path(__file__).parents[2] / "config"
    modes = {NodeConfig.load(p).mode for p in folder.glob("*.example.json")}
    assert modes == {"roadside", "mobile"}


def test_events_use_format_2_and_say_where_the_position_comes_from():
    play = Play()
    play(20)
    event = play.sent[-1]
    assert event["schema_version"] == "2.0"
    assert uuid.UUID(event["event_id"])
    assert event["location_quality"] == "NODE_POSITION"
    assert [e["severity"] for e in play.sent] == ["LOW", "HIGH"]
    assert event["simulated"] is False


def test_simulated_nodes_mark_their_events():
    sent = []
    EventLedger({"node_id": "N", "latitude": 1, "longitude": 1, "road_direction_deg": None,
                 "simulated": True}, sent.append).observe(
        "k", OBSTRUCTION, "CONFIRMED", 0.5, START, "v")
    assert sent[0]["simulated"] is True
    EventIn.model_validate(sent[0])


@pytest.mark.parametrize("state", ["CANDIDATE", "CONFIRMED", "CLEARED"])
@pytest.mark.parametrize("visibility", [None, "REDUCED", "SEVERE"])
@pytest.mark.parametrize("lane", [None, False, True])
def test_edge_and_backend_agree_on_severity(state, visibility, lane):
    assert severity(state, visibility, lane) == severity_of_old_event(
        state, visibility, lane).value


def test_sensor_values_change_no_hazard_result():
    """The sensor is not even an input to the pipeline."""
    import inspect
    assert "sensor" not in inspect.getsource(Pipeline).lower()
    assert CONFIG.sensor_file is None


def test_glare_limits_can_be_set_and_are_used(tmp_path):
    from avyukt_edge.mobile import MobilePipeline
    config = load(tmp_path, MOBILE | {"haze": {"glare_min_area": 0.05, "glare_check": False}})
    used = MobilePipeline(config, print)._haze._cfg
    assert (used.glare_min_area, used.glare_check) == (0.05, False)
    assert used.severe_above == 0.039  # the others keep their defaults


@pytest.mark.parametrize("bad", [
    {"glare_min_area": 0}, {"glare_min_area": 2}, {"glare_soft_share": 1.5}, {"glare_brightness": -1},
    {"reduced_above": 0.05}, {"smoothing_s": 0}, {"glare_check": "no"}, {"unknown": 1},
])
def test_bad_haze_settings_are_refused(tmp_path, bad):
    with pytest.raises((ValueError, TypeError)):
        load(tmp_path, MOBILE | {"haze": bad})


def test_haze_settings_are_for_a_moving_camera_only(tmp_path):
    with pytest.raises(ValueError, match="moving camera"):
        load(tmp_path, {"node_id": "N", "latitude": 1, "longitude": 1, "backend_url": "http://x",
                        "haze": {"glare_min_area": 0.05}})
