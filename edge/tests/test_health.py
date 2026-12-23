import numpy as np
import pytest

from avyukt_edge.camera import CameraState, HealthConfig, HealthMonitor

RNG = np.random.default_rng(1)
SCENE = RNG.integers(40, 200, (120, 160, 3), dtype=np.uint8)
BLACK = np.zeros_like(SCENE)
WHITE = np.full_like(SCENE, 255)
UNIFORM = np.full_like(SCENE, 128)


def noisy(image=SCENE):
    noise = RNG.integers(-2, 3, image.shape)
    return np.clip(image.astype(int) + noise, 0, 255).astype(np.uint8)


class Feed:
    def __init__(self):
        self.now = 0.0
        self.monitor = HealthMonitor(HealthConfig())
        self.monitor.connected(self.now)

    def play(self, seconds, make, fps=5):
        for _ in range(int(seconds * fps)):
            self.now += 1 / fps
            self.monitor.frame_received(self.now)
            self.monitor.analyse(make(), self.now)
        return self.monitor.snapshot(self.now)


@pytest.fixture
def feed():
    return Feed()


def test_never_online_before_a_frame():
    monitor = HealthMonitor()
    assert monitor.snapshot(0).state is CameraState.UNKNOWN
    monitor.connected(0)
    assert monitor.snapshot(1).state is CameraState.UNKNOWN
    assert monitor.snapshot(4).state is CameraState.DISCONNECTED


def test_live_static_scene_with_sensor_noise_stays_online(feed):
    snapshot = feed.play(60, noisy)
    assert snapshot.state is CameraState.ONLINE
    assert snapshot.usable
    assert snapshot.received_fps == pytest.approx(5, abs=0.3)


def test_stale_frames_are_not_online(feed):
    feed.play(5, noisy)
    snapshot = feed.monitor.snapshot(feed.now + 3.1)
    assert snapshot.state is CameraState.DISCONNECTED
    assert snapshot.reasons == ("STALE_FRAMES",)
    assert not snapshot.usable


def test_freeze_is_suspected_then_confirmed_then_recovers(feed):
    feed.play(5, noisy)
    assert feed.play(3, lambda: SCENE).state is CameraState.ONLINE
    assert feed.play(4, lambda: SCENE).state is CameraState.DEGRADED
    assert feed.play(10, lambda: SCENE).state is CameraState.FROZEN
    assert feed.play(1, noisy).state is CameraState.ONLINE


def test_feed_never_seen_changing_is_not_called_frozen(feed):
    snapshot = feed.play(60, lambda: SCENE)
    assert snapshot.state is CameraState.DEGRADED
    assert snapshot.reasons == ("UNCHANGED_FRAMES",)


@pytest.mark.parametrize("image, state, reason", [
    (BLACK, CameraState.UNDEREXPOSED, "UNDEREXPOSED"),
    (WHITE, CameraState.OVEREXPOSED, "OVEREXPOSED"),
    (UNIFORM, CameraState.DEGRADED, "LOW_DETAIL"),
])
def test_quality_faults_need_to_persist(feed, image, state, reason):
    feed.play(5, noisy)
    assert feed.play(1, lambda: noisy(image)).state is CameraState.ONLINE
    snapshot = feed.play(3, lambda: noisy(image))
    assert snapshot.state is state
    assert snapshot.reasons == (reason,)
    assert feed.play(1, noisy).state is CameraState.ONLINE


def test_low_frame_rate_is_degraded(feed):
    snapshot = feed.play(20, noisy, fps=0.5)
    assert snapshot.state is CameraState.DEGRADED
    assert snapshot.reasons == ("LOW_FPS",)


def test_reconnect_does_not_inherit_old_frames(feed):
    feed.play(5, noisy)
    feed.monitor.disconnected("CONNECTION_LOST")
    assert feed.monitor.snapshot(feed.now).state is CameraState.DISCONNECTED
    feed.monitor.connected(feed.now + 0.5)
    snapshot = feed.monitor.snapshot(feed.now + 0.6)
    assert snapshot.state is CameraState.UNKNOWN
    assert snapshot.reconnects == 1


@pytest.mark.parametrize("bad", [
    {"stale_timeout_s": 0}, {"dark_fraction": 1.5},
    {"freeze_suspect_s": 10, "freeze_confirm_s": 5},
])
def test_invalid_config_is_rejected(bad):
    with pytest.raises(ValueError):
        HealthConfig(**bad)
