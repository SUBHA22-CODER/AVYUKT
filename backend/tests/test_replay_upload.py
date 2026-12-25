"""Uploading a video on the admin page. The dashboard program does the rest."""

import json

import pytest
from fastapi.testclient import TestClient
from test_api import AUTH, KEY

from avyukt_backend.app import Settings, create_app

ADMIN = {"Authorization": "Bearer admin-token-0123456789"}
PATH = "/api/v1/replay/video?camera=fixed&kind=mp4&road_top=50"


@pytest.fixture
def made(tmp_path):
    def make(uploads=True, **more):
        folder = tmp_path / "uploads"
        folder.mkdir(exist_ok=True)
        return TestClient(create_app(Settings(
            {"NODE-01": KEY}, "admin-token-0123456789", str(tmp_path / "t.db"),
            replay_uploads=str(folder) if uploads else None, **more))), folder
    return make


def test_a_video_is_kept_and_asked_for(made):
    client, folder = made()
    video = bytes(range(256)) * 400  # larger than any other request may be
    answer = client.post(PATH, content=video, headers=ADMIN)
    assert answer.status_code == 202
    request = json.loads((folder / "request.json").read_text())
    assert request == {"id": answer.json()["id"], "file": f"{answer.json()['id']}.mp4",
                       "camera": "fixed", "road_top": 50}
    assert (folder / request["file"]).read_bytes() == video


def test_only_the_operator_may_upload(made):
    client, folder = made()
    assert client.post(PATH, content=b"x").status_code == 401
    assert client.post(PATH, content=b"x", headers=AUTH).status_code == 401
    assert client.get("/api/v1/replay/upload").status_code == 401
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize("query", [
    "camera=drone&kind=mp4", "camera=fixed&kind=exe", "camera=fixed&kind=../x",
    "camera=fixed&kind=mp4&road_top=95", "kind=mp4"])
def test_unknown_choices_are_refused(made, query):
    client, folder = made()
    answer = client.post(f"/api/v1/replay/video?{query}", content=b"x", headers=ADMIN)
    assert answer.status_code == 422
    assert list(folder.iterdir()) == []


def test_too_large_and_empty_videos_are_refused(made):
    client, folder = made(max_upload_bytes=10)
    assert client.post(PATH, content=b"x" * 11, headers=ADMIN).status_code == 413
    assert client.post(PATH, content=b"", headers=ADMIN).status_code == 422
    assert list(folder.iterdir()) == []


def test_switched_off_unless_the_dashboard_program_runs(made):
    client, _ = made(uploads=False)
    assert client.post(PATH, content=b"x", headers=ADMIN).status_code == 404
    assert client.post(PATH, content=b"x" * 20_000, headers=ADMIN).status_code == 413


def test_tells_how_far_the_program_is(made):
    client, folder = made()
    assert client.get("/api/v1/replay/upload", headers=ADMIN).json() == {"state": "NONE"}
    (folder / "status.json").write_text('{"id": "a", "state": "FAILED", "reason": "UNREADABLE"}')
    assert client.get("/api/v1/replay/upload", headers=ADMIN).json()["reason"] == "UNREADABLE"


def test_the_uploaded_video_replaces_the_first_one(made, tmp_path):
    first = tmp_path / "first.mp4"
    first.write_bytes(b"first")
    client, folder = made(replay_video=str(first))
    assert client.get("/api/v1/replay/video", headers=ADMIN).content == b"first"
    (folder / "abc.mp4").write_bytes(b"second")
    (folder / "current.json").write_text('{"file": "abc.mp4"}')
    assert client.get("/api/v1/replay/video", headers=ADMIN).content == b"second"


def test_admin_page_may_play_a_video(made):
    page = made()[0].get("/admin")
    assert "admin.js" in page.text
    assert "media-src blob:" in page.headers["content-security-policy"]


def test_a_ready_demo_can_be_started(made):
    client, folder = made()
    assert client.get("/api/v1/replay/demos", headers=ADMIN).json() == {"demos": []}
    (folder / "demos.json").write_text('{"demos": ["ride"]}')
    assert client.get("/api/v1/replay/demos", headers=ADMIN).json() == {"demos": ["ride"]}
    assert client.post("/api/v1/replay/demos/ride").status_code == 401
    assert client.post("/api/v1/replay/demos/other", headers=ADMIN, content=b"").status_code == 404
    answer = client.post("/api/v1/replay/demos/ride", headers=ADMIN, content=b"")
    assert answer.status_code == 202
    assert json.loads((folder / "request.json").read_text()) == {
        "id": answer.json()["id"], "demo": "ride"}
