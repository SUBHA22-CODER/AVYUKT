"""Reader behaviour with scripted sources and a real local MJPEG server."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
import pytest

from avyukt_edge.camera import (
    CameraConfig, CameraReader, CameraState, HealthConfig, NetworkStreamSource,
    SourceDisconnected, SourceEnded,
)
from avyukt_edge.camera.sources import redact_url

RNG = np.random.default_rng(2)
# sample_fps is far above the scripted rate so every frame is sampled, even with
# the 15.6 ms monotonic clock of older Pythons on Windows.
FAST = CameraConfig(
    sample_fps=1000, backoff_initial_s=0.05, backoff_max_s=0.2,
    max_consecutive_malformed=3, health=HealthConfig(stale_timeout_s=0.5),
)


def image():
    return RNG.integers(0, 255, (120, 160, 3), dtype=np.uint8)


def wait_for(condition, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.02)
    pytest.fail("condition not reached in time")


class ScriptedSource:
    """Each open() plays the next script: callables run, exceptions are raised."""

    def __init__(self, *connections):
        self._connections = iter(connections)
        self.opens = 0
        self.closed = True

    def open(self):
        self.opens += 1
        script = next(self._connections)
        if isinstance(script, Exception):
            raise script
        self._script = iter(script)
        self.closed = False

    def read(self):
        time.sleep(0.02)
        item = next(self._script)
        if isinstance(item, Exception):
            raise item
        return item() if callable(item) else item

    def close(self):
        self.closed = True


def drain(reader):
    frames = []
    while (frame := reader.get_frame(timeout=2)) is not None:
        frames.append(frame)
    return frames


def test_reconnects_after_loss_and_failed_open():
    source = ScriptedSource(
        [image, SourceDisconnected("lost")],
        SourceDisconnected("refused"),
        RuntimeError("adapter bug"),
        [image, image, SourceEnded("done")],
    )
    with CameraReader(source, FAST) as reader:
        frames = drain(reader)
        health = reader.health()
    assert source.opens == 4
    assert frames[-1].connection_id == 2
    assert frames[-1].received_at.utcoffset().total_seconds() == 0
    assert health.reconnects == 1
    assert health.state is CameraState.DISCONNECTED
    assert health.reasons == ("SOURCE_ENDED",)
    assert source.closed


def test_queued_frames_are_discarded_when_connection_is_lost():
    source = ScriptedSource(
        [image, image, SourceDisconnected("lost")],
        *[SourceDisconnected("refused")] * 100,
    )
    with CameraReader(source, FAST) as reader:
        wait_for(lambda: source.opens >= 2)
        assert reader.get_frame(timeout=0) is None
        assert reader.dropped_frames == 2
        assert not reader.health().usable


def test_malformed_frames_are_counted_and_force_reconnect():
    bad = [None, np.zeros((0, 0, 3), np.uint8), np.zeros((4, 4), np.uint8)]
    source = ScriptedSource(bad + [image], [image, SourceEnded("done")])
    with CameraReader(source, FAST) as reader:
        frames = drain(reader)
        assert reader.health().malformed_frames == 3
    assert source.opens == 2
    assert len(frames) == 1


def test_large_frames_are_downscaled():
    big = np.zeros((1080, 1920, 3), np.uint8)
    source = ScriptedSource([big, SourceEnded("done")])
    with CameraReader(source, CameraConfig(max_width=640)) as reader:
        assert reader.get_frame().image.shape == (360, 640, 3)


def test_hung_read_becomes_disconnected():
    release = threading.Event()

    def hang():
        release.wait(10)
        raise SourceEnded("done")

    reader = CameraReader(ScriptedSource([image, hang]), FAST)
    reader.start()
    try:
        wait_for(lambda: reader.health().state is CameraState.ONLINE)
        wait_for(lambda: reader.health().reasons == ("STALE_FRAMES",))
        assert reader.running
    finally:
        release.set()
        assert reader.stop()


def test_url_validation_and_redaction():
    with pytest.raises(ValueError):
        NetworkStreamSource("video.mp4")
    url = "http://user:p@ss@10.0.0.5:8080/video?token=abc"
    assert redact_url(url) == "http://***@10.0.0.5:8080/video?***"
    assert "abc" not in str(NetworkStreamSource(url))


class MjpegServer:
    """Minimal stand-in for a phone camera app. mode: stream, drop or hang."""

    def __init__(self):
        self.mode = "stream"
        self.shutdown = threading.Event()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if outer.mode == "drop":
                    self.send_error(503)
                    return
                self.send_response(200)
                self.send_header(
                    "Content-Type", "multipart/x-mixed-replace; boundary=frame"
                )
                self.end_headers()
                try:
                    while not outer.shutdown.is_set():
                        if outer.mode == "drop":
                            return
                        if outer.mode == "stream":
                            data = cv2.imencode(".jpg", image())[1].tobytes()
                            self.wfile.write(
                                b"--frame\r\nContent-Type: image/jpeg\r\n"
                                b"Content-Length: %d\r\n\r\n%s\r\n" % (len(data), data)
                            )
                        time.sleep(0.03)
                except OSError:
                    pass

            def log_message(self, *_):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_port}/video"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self):
        self.shutdown.set()
        self._server.shutdown()
        self._server.server_close()


@pytest.mark.parametrize("fault", ["drop", "hang"])
def test_real_mjpeg_stream_fails_and_recovers(fault):
    server = MjpegServer()
    source = NetworkStreamSource(server.url, open_timeout_s=2, read_timeout_s=1)
    reader = CameraReader(source, FAST)
    reader.start()
    try:
        wait_for(lambda: reader.health().usable, 20)
        assert reader.get_frame().image.shape == (120, 160, 3)
        server.mode = fault
        # Not just stale: the read must time out and the connection be dropped.
        wait_for(lambda: reader.health().reasons == ("CONNECTION_LOST",), 20)
        server.mode = "stream"
        wait_for(lambda: reader.health().usable and reader.health().reconnects, 30)
        assert reader.get_frame().connection_id >= 2
    finally:
        assert reader.stop()
        server.close()
