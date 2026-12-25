"""The phone's live picture: for the operator only, and only while it is connected."""

from fastapi.testclient import TestClient
from test_api import AUTH, KEY

from avyukt_backend.app import Settings, create_app

ADMIN = {"Authorization": "Bearer admin-token-0123456789"}


def made(tmp_path, **more):
    return TestClient(create_app(Settings(
        {"NODE-01": KEY}, "admin-token-0123456789", str(tmp_path / "t.db"), **more)))


def test_picture_is_for_the_operator_only(tmp_path):
    (tmp_path / "live.json").write_text('{"frame": 7}')
    client = made(tmp_path, live_file=str(tmp_path / "live.json"))
    assert client.get("/api/v1/live").status_code == 401
    assert client.get("/api/v1/live", headers=AUTH).status_code == 401
    assert client.get("/api/v1/live", headers=ADMIN).json() == {"frame": 7}
    assert client.get("/api/v1/replay", headers=ADMIN).status_code == 404


def test_says_when_no_phone_is_connected(tmp_path):
    for more in ({}, {"live_file": str(tmp_path / "missing.json")}):
        answer = made(tmp_path, **more).get("/api/v1/live", headers=ADMIN)
        assert (answer.status_code, answer.json()["error"]["code"]) == (404, "NO_LIVE_CAMERA")


def test_page_is_not_called_a_replay(tmp_path):
    page = made(tmp_path).get("/admin/live").text
    assert "LIVE PHONE CAMERA" in page and "REPLAY" not in page
