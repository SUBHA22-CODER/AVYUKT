"""The readings of the board's sensors: for the operator only."""

from test_live_page import ADMIN, made


def test_readings_are_for_the_operator_only(tmp_path):
    (tmp_path / "e.json").write_text('{"board": "CONNECTED"}')
    client = made(tmp_path, environment_file=str(tmp_path / "e.json"))
    assert client.get("/api/v1/environment").status_code == 401
    answer = client.get("/api/v1/environment", headers=ADMIN)
    assert answer.json() == {"board": "CONNECTED"} and float(answer.headers["X-Age-S"]) < 5


def test_says_when_no_board_is_set_up(tmp_path):
    answer = made(tmp_path).get("/api/v1/environment", headers=ADMIN)
    assert (answer.status_code, answer.json()["error"]["code"]) == (404, "NO_SENSORS")
