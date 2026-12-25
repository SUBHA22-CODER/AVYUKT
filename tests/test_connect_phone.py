"""Connecting a phone: addresses, login problems and secrets."""

import base64
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import connect_phone as phone
import pytest


@pytest.mark.parametrize("text, expected", [
    ("192.168.43.1:8080", ("192.168.43.1", 8080)), ("http://10.0.0.5:9000/video", ("10.0.0.5", 9000)),
    (" 10.0.0.5 ", ("10.0.0.5", 8080)), ("10.0.0.5.9000", ("10.0.0.5", 9000))])
def test_address_as_shown_by_the_app(text, expected):
    assert phone.address_of(text) == expected


@pytest.mark.parametrize("text", ["", "my phone", "user:word@10.0.0.5", "10.0.0.5:99999"])
def test_other_text_is_refused(text):
    with pytest.raises(ValueError):
        phone.address_of(text)


def test_special_characters_in_a_password_do_not_change_the_address():
    url = phone.stream_url("10.0.0.5", 8080, "me", "a@b/c:d#e")
    login, _, rest = url.rpartition("@")
    assert (login, rest) == ("http://me:a%40b%2Fc%3Ad%23e", "10.0.0.5:8080/video")


@pytest.fixture
def camera():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            right = "Basic " + base64.b64encode(b"me:right").decode()
            ok = self.headers.get("Authorization") == right
            self.send_response(200 if ok else 401)
            self.send_header(*(("Content-Type", "multipart/x-mixed-replace;boundary=x") if ok
                               else ("WWW-Authenticate", 'Basic realm="cam"')))
            self.end_headers()

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()


def test_login_is_checked_and_the_password_never_repeated(camera):
    assert phone.problem_with("127.0.0.1", camera, "me", "right") is None
    answer = phone.problem_with("127.0.0.1", camera, "me", "wrong-secret")
    assert "refused" in answer and "wrong-secret" not in answer


def test_a_silent_phone_is_explained():
    assert "does not answer" in phone.problem_with("127.0.0.1", 9, "me", "x")


def test_a_phone_standing_still_can_confirm_but_its_place_is_marked_as_made_up():
    still = phone.camera_program(True, 40, "http://x")
    assert still["mode"] == "roadside" and still["simulated"] is True
    assert still["lane_polygon"][0] == [0, 0.4]
    assert "made-up position" in still["label"]


def test_a_phone_on_a_motorcycle_uses_only_real_positions():
    ride = phone.camera_program(False, 45, "http://x")
    assert ride["mode"] == "mobile" and "simulated" not in ride and "latitude" not in ride
    assert ride["location_file"]


def test_finds_the_running_dashboard(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "PORT", tmp_path / "port.txt")
    assert phone.dashboard_port() == 8010
    (tmp_path / "port.txt").write_text("8011")
    assert phone.dashboard_port() == 8011


class Program:
    """Stands for the camera program."""

    def __init__(self):
        self.ended = None

    def poll(self):
        return self.ended

    def terminate(self):
        self.ended = 1

    def wait(self, timeout=None):
        return self.ended


@pytest.fixture
def from_page(tmp_path, monkeypatch):
    import phone_control
    monkeypatch.setattr(phone_control, "WORK", tmp_path)
    monkeypatch.setattr(phone_control, "LIVE_VIEW", tmp_path / "live-view.json")
    started = []

    def start(*args, cwd, **env):
        started.append((args, env, Program()))
        return started[-1][2]

    control = phone_control.PhoneControl("http://x", {"PHONE-01": "k" * 20}, start=start)
    return control, started, tmp_path


def wish(port, **changes):
    return {"address": f"127.0.0.1:{port}", "user": "me", "password": "right",
            "camera": "fixed", "road_top": 40} | changes


def test_page_connects_and_disconnects_and_the_password_is_in_no_file(camera, from_page):
    control, started, folder = from_page
    assert control.connect(wish(camera)) == {"connected": True}
    args, env, program = started[0]
    assert "right" not in " ".join(args) and "right" in env["AVYUKT_CAMERA_URL"]
    assert all("right" not in file.read_text() for file in folder.iterdir())
    (folder / "live-view.json").write_text("{}")
    assert control.disconnect() == {"connected": False}
    assert program.ended is not None and not (folder / "live-view.json").exists()


def test_page_is_told_what_is_wrong_and_nothing_starts(camera, from_page):
    control, started, _ = from_page
    assert "refused" in control.connect(wish(camera, password="wrong-secret"))["problem"]
    assert "address" in control.connect(wish(camera, address="my phone"))["problem"]
    assert "address" in control.connect(wish(camera, address="8.8.8.8:80"))["problem"]
    assert started == []


def test_a_wrong_login_leaves_the_connected_phone_alone(camera, from_page):
    control, started, _ = from_page
    control.connect(wish(camera))
    control.connect(wish(camera, password="wrong"))
    assert control.state() == {"connected": True} and len(started) == 1


def test_a_moving_phone_claims_no_position(camera, from_page):
    import json
    control, _, folder = from_page
    control.connect(wish(camera, camera="motorcycle"))
    settings = json.loads((folder / "PHONE-01.json").read_text())
    assert settings["mode"] == "mobile"
    assert not {"latitude", "location_file"} & set(settings)


def test_the_picture_goes_when_the_program_ends_by_itself(camera, from_page):
    control, started, folder = from_page
    control.connect(wish(camera))
    (folder / "live-view.json").write_text("{}")
    started[0][2].ended = 1
    assert control.state() == {"connected": False}
    assert not (folder / "live-view.json").exists()


def test_only_the_backend_with_the_secret_is_answered(from_page):
    from multiprocessing import AuthenticationError
    from multiprocessing.connection import Client
    control, _, _ = from_page
    port, _, secret = control.listen().partition(":")
    with pytest.raises(AuthenticationError):
        Client(("127.0.0.1", int(port)), authkey=b"guess")
    with Client(("127.0.0.1", int(port)), authkey=secret.encode()) as line:
        line.send_bytes(b'{"action": "state"}')
        assert line.recv_bytes() == b'{"connected": false}'


def test_a_picture_being_read_is_deleted_a_moment_later(camera, from_page, monkeypatch):
    from pathlib import Path
    control, _, folder = from_page
    control.connect(wish(camera))
    (folder / "live-view.json").write_text("{}")
    real, tries = Path.unlink, []

    def unlink(self, **more):
        tries.append(self)
        if len(tries) < 4:
            raise PermissionError
        real(self, **more)

    monkeypatch.setattr(Path, "unlink", unlink)
    assert control.disconnect() == {"connected": False}
    assert not (folder / "live-view.json").exists()
