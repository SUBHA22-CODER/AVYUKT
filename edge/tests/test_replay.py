import json
import runpy
from pathlib import Path

import pytest

from avyukt_edge import check_camera
from avyukt_edge.camera import (
    CameraConfig, CameraReader, SourceDisconnected, VideoFileSource, replay,
)

SCRIPT = Path(__file__).parents[1] / "scripts" / "make_synthetic_clip.py"


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    path = tmp_path_factory.mktemp("clips") / "synthetic.avi"
    runpy.run_path(str(SCRIPT))["write_clip"](path)
    return path


def transitions(path):
    result = []
    for frame, health in replay(VideoFileSource(path)):
        if not result or result[-1][1] != health.state.value:
            result.append((round(frame.timestamp, 1), health.state.value))
    return result


def test_replay_reports_expected_states_and_is_repeatable(clip):
    first = transitions(clip)
    assert [state for _, state in first] == [
        "ONLINE", "DEGRADED", "FROZEN", "ONLINE", "UNDEREXPOSED", "ONLINE",
    ]
    assert first == transitions(clip)


def test_replay_samples_at_requested_rate(clip):
    frames = list(replay(VideoFileSource(clip), CameraConfig(sample_fps=2)))
    assert len(frames) == 90  # 45 s at 2 fps


def test_realtime_file_is_paced(clip):
    with CameraReader(VideoFileSource(clip, realtime=True)) as reader:
        frames = [reader.get_frame() for _ in range(4)]
    assert frames[3].timestamp - frames[0].timestamp == pytest.approx(0.6, abs=0.25)


def test_missing_file():
    with pytest.raises(SourceDisconnected):
        next(replay(VideoFileSource("does-not-exist.mp4")))


def test_command_line(clip, capsys, monkeypatch):
    assert check_camera.main(["--file", str(clip)]) == 0
    output = capsys.readouterr().out
    assert json.loads(output[output.index("{"):])["sampled_frames"] == 225
    assert check_camera.main(["--file", "does-not-exist.mp4"]) == 2
    monkeypatch.delenv("AVYUKT_CAMERA_URL", raising=False)
    with pytest.raises(SystemExit):
        check_camera.main([])
