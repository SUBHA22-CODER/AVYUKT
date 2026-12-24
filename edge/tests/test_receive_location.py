"""Positions sent by a phone, over real local HTTP. All positions are made up."""

import http.client
import json
import logging
import threading
from datetime import datetime, timezone

import pytest

from avyukt_edge.location import LocationFile
from avyukt_edge.receive_location import main, make_server

TOKEN = "phone-token-for-tests"


@pytest.fixture
def phone(tmp_path):
    path = tmp_path / "location.json"
    server = make_server("127.0.0.1", 0, TOKEN, path)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def send(body, token=TOKEN, method="POST", target="/location"):
        link = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        link.request(method, target, data, {"Authorization": f"Bearer {token}"} if token else {})
        answer = link.getresponse()
        text = answer.read().decode()
        link.close()
        return answer.status, text

    send.file, send.path = LocationFile(path), path
    yield send
    server.shutdown()
    server.server_close()


def now():
    return datetime.now(timezone.utc)


def fix(**changes):
    return {"lat": 12.5, "lon": 77.5, "acc": 5.0, "spd": 14.0, "dir": 90.0,
            "time": int(now().timestamp())} | changes


def test_a_position_reaches_the_file_the_node_reads(phone):
    assert phone(fix())[0] == 204
    seen = phone.file.read(now(), 0)
    assert (seen.latitude, seen.longitude, seen.accuracy_m) == (12.5, 77.5, 5)
    assert (seen.speed_mps, seen.heading_deg) == (14, 90)


def test_a_heading_of_exactly_zero_means_that_the_phone_has_none(phone):
    phone(fix(dir=0.0))
    assert phone.file.read(now(), 0).heading_deg is None


@pytest.mark.parametrize("token", [None, "", "wrong", TOKEN + "x"])
def test_only_the_owners_phone_may_send(phone, token):
    assert phone(fix(), token=token)[0] == 401
    assert not phone.path.exists()


@pytest.mark.parametrize("body", [
    b"", b"nonsense", b"[]", b"\xff\xfe", fix(lat=95), fix(lat=None), fix(lat=0, lon=0),
    fix(acc=5000), fix(time="soon"), fix(time=1e30), fix(time=True), {},
])
def test_bad_positions_are_refused(phone, body):
    assert phone(body)[0] == 400
    assert not phone.path.exists()


def test_old_positions_sent_late_do_not_replace_newer_ones(phone):
    """The phone keeps what it could not send and tries again later."""
    current = int(now().timestamp())
    assert phone(fix(time=current))[0] == 204
    assert phone(fix(time=current - 60, lat=13.0))[0] == 204  # or it would try for ever
    assert phone.file.read(now(), 0).latitude == 12.5
    assert phone(fix(time=current + 3600, lat=13.0))[0] == 400  # would block all that follow
    assert phone.file.read(now(), 0).latitude == 12.5


def test_large_bodies_and_other_addresses_are_refused(phone):
    assert phone(b"x" * 5000)[0] == 413
    assert phone(fix(), target="/other")[0] == 404
    assert phone(fix(), method="GET")[0] in (404, 501)


def test_positions_and_the_token_are_never_logged(phone, caplog, capfd):
    with caplog.at_level(logging.DEBUG):
        phone(fix())
        phone(fix(lat=95))
        phone(fix(), token="wrong")
    said = caplog.text + "".join(capfd.readouterr())
    assert not any(secret in said for secret in ("12.5", "77.5", TOKEN))


def test_a_weak_or_missing_token_stops_the_start(tmp_path, monkeypatch, capsys):
    for token in ("", "short"):
        monkeypatch.setenv("AVYUKT_PHONE_TOKEN", token)
        with pytest.raises(SystemExit):
            main(["--output", str(tmp_path / "l.json")])
