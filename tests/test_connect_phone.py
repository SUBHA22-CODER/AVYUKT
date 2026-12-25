"""Connecting a phone: addresses, login problems and secrets."""

import base64
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import connect_phone as phone
import pytest


@pytest.mark.parametrize("text, expected", [
    ("192.168.43.1:8080", ("192.168.43.1", 8080)), ("http://10.0.0.5:9000/video", ("10.0.0.5", 9000)),
    (" 10.0.0.5 ", ("10.0.0.5", 8080))])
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
