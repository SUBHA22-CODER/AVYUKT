import numpy as np
import pytest

from avyukt_edge.detection import Detection, YoloxDetector
from avyukt_edge.obstruction import ObstructionMonitor, Stage, iou

SIZE = (640, 360)
LANE = [[0.25, 0.2], [0.75, 0.2], [0.75, 1.0], [0.25, 1.0]]
RNG = np.random.default_rng(6)


def seen(x=300, y=200, label="car", score=0.8, size=80, jitter=1.0):
    dx, dy = RNG.uniform(-jitter, jitter, 2)
    return Detection(label, score, (x + dx, y + dy, x + size + dx, y + size * 0.6 + dy))


class Play:
    def __init__(self, lane=LANE):
        self.monitor = ObstructionMonitor(lane_polygon=lane)
        self.now = 0.0
        self.cleared = []

    def __call__(self, seconds, make=lambda i: [], absence_reliable=True):
        result = []
        for index in range(int(seconds * 5)):
            self.now += 0.2
            result, cleared = self.monitor.update(
                make(index), SIZE, self.now, absence_reliable)
            self.cleared += cleared
        return result


@pytest.fixture
def play():
    return Play()


def test_stationary_vehicle_becomes_candidate_then_confirmed_then_clears(play):
    assert play(4, lambda i: [seen()]) == []
    [candidate] = play(4, lambda i: [seen()])
    assert (candidate.stage, candidate.lane_occupied) == (Stage.CANDIDATE, True)
    [confirmed] = play(10, lambda i: [seen()])
    assert (confirmed.stage, confirmed.key) == (Stage.CONFIRMED, candidate.key)
    assert play(4)  # a short dropout does not clear it
    assert play(2) == []
    assert play.cleared == [candidate.key]


@pytest.mark.parametrize("speed", [1.0, 6.0])
def test_moving_and_creeping_traffic_is_ignored(play, speed):
    for _ in range(3):
        assert play(20, lambda i: [seen(x=160 + i * speed)]) == []
        play(6)


def test_vehicle_on_the_shoulder_is_ignored(play):
    assert play(30, lambda i: [seen(x=20)]) == []


def test_queue_is_not_confirmed(play):
    results = play(30, lambda i: [seen(x=300, y=y) for y in (80, 160, 240)])
    assert len(results) == 3
    assert all(r.stage is Stage.CANDIDATE and "POSSIBLE_QUEUE" in r.reasons for r in results)


def test_without_a_lane_nothing_is_confirmed():
    [result] = Play(lane=None)(30, lambda i: [seen()])
    assert (result.stage, result.lane_occupied) == (Stage.CANDIDATE, None)


def test_flickering_or_weak_detections_are_not_confirmed(play):
    assert play(30, lambda i: [seen()] if i % 3 == 0 else []) == []
    [weak] = Play()(30, lambda i: [seen(score=0.36)])
    assert (weak.stage, weak.reasons) == (Stage.CANDIDATE, ("LOW_CONFIDENCE",))


def test_changing_label_is_still_one_object(play):
    [result] = play(20, lambda i: [seen(label="truck" if i % 3 else "car")])
    assert (result.stage, result.label) == (Stage.CONFIRMED, "truck")


def test_camera_shake_delays_confirmation(play):
    assert play(30, lambda i: [seen(jitter=40)]) == []


def test_object_hidden_by_fog_is_not_cleared(play):
    [before] = play(20, lambda i: [seen()])
    assert play(20, absence_reliable=False) == []
    assert play.cleared == []
    [after] = play(6, lambda i: [seen()])
    assert after.key == before.key


def test_same_object_keeps_its_key_after_a_camera_outage(play):
    [before] = play(20, lambda i: [seen()])
    play.monitor.interrupt()
    play.now += 10
    [after] = play(6, lambda i: [seen()])
    assert after.key == before.key
    assert play.cleared == []


def test_object_that_drives_off_is_cleared(play):
    [before] = play(20, lambda i: [seen()])
    play(4, lambda i: [seen(x=300 + 4 * i)])
    assert play.cleared == [before.key]


def test_iou():
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1
    assert iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0
    assert iou((0, 0, 10, 10), (0, 0, 10, 5)) == 0.5


def test_missing_model_is_reported():
    with pytest.raises(FileNotFoundError):
        YoloxDetector("missing.onnx")
