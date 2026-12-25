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


LOGIN = {"address": "10.0.0.5:8080", "user": "me", "password": "phone-secret",
         "camera": "fixed", "road_top": 45}


def controlled(tmp_path, answer, host="127.0.0.1"):
    """A backend whose dashboard program gives this answer, and what it was asked."""
    import json
    import threading
    from multiprocessing.connection import Listener
    listener, asked = Listener(("127.0.0.1", 0), authkey=b"s"), []

    def serve():
        with listener.accept() as line:
            asked.append(json.loads(line.recv_bytes()))
            line.send_bytes(json.dumps(answer).encode())

    threading.Thread(target=serve, daemon=True).start()
    app = create_app(Settings({"NODE-01": KEY}, "admin-token-0123456789", str(tmp_path / "t.db"),
                              camera_control=f"{listener.address[1]}:s"))
    return TestClient(app, client=(host, 5000)), asked


def test_phone_is_connected_from_the_page(tmp_path):
    client, asked = controlled(tmp_path, {"connected": True})
    answer = client.post("/api/v1/live/camera", json=LOGIN, headers=ADMIN)
    assert (answer.status_code, answer.json()) == (200, {"connected": True})
    assert asked == [LOGIN | {"action": "connect"}]


def test_password_is_taken_only_on_this_computer_and_from_the_operator(tmp_path, caplog):
    client, asked = controlled(tmp_path, {}, host="10.0.0.9")
    answer = client.post("/api/v1/live/camera", json=LOGIN, headers=ADMIN)
    assert (answer.status_code, answer.json()["error"]["code"]) == (403, "THIS_COMPUTER_ONLY")
    assert client.post("/api/v1/live/camera", json=LOGIN).status_code == 401
    here = TestClient(client.app, client=("127.0.0.1", 5000))
    wrong = here.post("/api/v1/live/camera", json=LOGIN | {"camera": "x"}, headers=ADMIN)
    assert wrong.status_code == 422
    assert asked == [] and "phone-secret" not in caplog.text + wrong.text + answer.text


def test_problem_with_the_phone_is_passed_on(tmp_path):
    client, _ = controlled(tmp_path, {"problem": "The phone does not answer."})
    answer = client.post("/api/v1/live/camera", json=LOGIN, headers=ADMIN)
    assert (answer.status_code, answer.json()["error"]["message"]) == (
        409, "The phone does not answer.")


def test_without_the_dashboard_program_no_phone_can_be_connected(tmp_path):
    client = TestClient(made(tmp_path).app, client=("127.0.0.1", 5000))
    assert client.post("/api/v1/live/camera", json=LOGIN, headers=ADMIN).status_code == 404
    assert client.delete("/api/v1/live/camera", headers=ADMIN).status_code == 404
