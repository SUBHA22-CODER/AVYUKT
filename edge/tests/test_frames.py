import numpy as np
import pytest

from avyukt_edge.camera import Frame, FrameQueue


def frame(seq, timestamp=0.0):
    return Frame(np.zeros((2, 2, 3), np.uint8), seq, timestamp, None, 1)


def test_full_queue_drops_oldest():
    queue = FrameQueue(2)
    for seq in range(5):
        queue.put(frame(seq))
    assert len(queue) == 2
    assert queue.dropped == 3
    assert [queue.get(0).seq, queue.get(0).seq] == [3, 4]


def test_expired_frames_are_skipped():
    queue = FrameQueue(3, clock=lambda: 10.0)
    queue.put(frame(0, timestamp=5.0))
    queue.put(frame(1, timestamp=9.5))
    assert queue.get(0, max_age=1.0).seq == 1
    assert queue.get(0, max_age=1.0) is None
    assert queue.dropped == 1


def test_close_keeps_queued_frames_and_does_not_block():
    queue = FrameQueue(2)
    queue.put(frame(0))
    queue.close()
    assert queue.get(60).seq == 0
    assert queue.get(60) is None


def test_rejects_unbounded_size():
    with pytest.raises(ValueError):
        FrameQueue(0)
