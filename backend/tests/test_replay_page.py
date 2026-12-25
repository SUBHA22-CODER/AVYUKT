"""The replay page's picture: for the operator only, and only when it is switched on."""

import os

import pytest
from fastapi.testclient import TestClient
from test_api import AUTH, KEY

from avyukt_backend.app import Settings, create_app


@pytest.fixture
def made(tmp_path):
    def make(file=None):
        return TestClient(create_app(Settings(
            {"NODE-01": KEY}, "admin-token-0123456789", str(tmp_path / "t.db"), replay_file=file)))
    return make


def test_needs_the_admin_token(made, tmp_path):
    (tmp_path / "v.json").write_text("{}")
    client = made(str(tmp_path / "v.json"))
    assert client.get("/api/v1/replay").status_code == 401
    assert client.get("/api/v1/replay", headers=AUTH).status_code == 401


def test_without_a_replay_it_says_so(made, tmp_path):
    for file in (None, str(tmp_path / "missing.json")):
        answer = made(file).get("/api/v1/replay", headers=headers())
        assert (answer.status_code, answer.json()["error"]["code"]) == (404, "NO_REPLAY")


def headers():
    return {"Authorization": "Bearer admin-token-0123456789"}


def test_gives_the_record_and_its_age(made, tmp_path):
    file = tmp_path / "v.json"
    file.write_text('{"frame": 7}')
    os.utime(file, (file.stat().st_mtime - 30,) * 2)
    answer = made(str(file)).get("/api/v1/replay", headers=headers())
    assert answer.json() == {"frame": 7}
    assert 29 <= float(answer.headers["x-age-s"]) <= 40
    assert answer.headers["cache-control"] == "no-store"


def test_page_is_served(made):
    assert "replay.js" in made().get("/replay").text


def test_video_is_for_the_operator_only(tmp_path):
    video = tmp_path / "ride.mp4"
    video.write_bytes(b"0123456789")
    client = TestClient(create_app(Settings(
        {"NODE-01": KEY}, "admin-token-0123456789", str(tmp_path / "t.db"),
        replay_video=str(video))))
    assert client.get("/api/v1/replay/video").status_code == 401
    answer = client.get("/api/v1/replay/video", headers=headers())
    assert (answer.content, answer.headers["cache-control"]) == (b"0123456789", "no-store")
    video.unlink()
    assert client.get("/api/v1/replay/video", headers=headers()).status_code == 404


def test_only_the_replay_page_may_play_a_video(made):
    client = made()
    assert "media-src blob:" in client.get("/replay").headers["content-security-policy"]
    assert "blob:" not in client.get("/console").headers["content-security-policy"]
    assert client.get("/api/v1/replay/video", headers=headers()).status_code == 404
