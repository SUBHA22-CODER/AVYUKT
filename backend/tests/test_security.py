"""Attempts to misuse the API. Local and harmless. See docs/PHASE_7_SECURITY_AUDIT.md."""

import json
import logging
import socket
import threading
import time
import uuid

import pytest
import uvicorn
from fastapi.testclient import TestClient
from test_api import (  # noqa: F401  (client and clock are fixtures)
    ADMIN, ADMIN_AUTH, AUTH, KEY, OTHER, client, clock, code, heartbeat, nearby, send,
)
from test_schema_v2 import event2

from avyukt_backend import app as app_module
from avyukt_backend.app import Settings, create_app
from avyukt_backend.logs import configure

RIDER = {"latitude": 22.575, "longitude": 88.36, "accuracy_m": 10}
HEADERS = ("x-content-type-options", "referrer-policy", "cache-control",
           "content-security-policy")
EVENT = "/api/v1/events/" + event2()["event_id"]


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


# --- Who may do what ---------------------------------------------------------

OPERATOR = [("GET", "/api/v1/nodes", None), ("GET", "/api/v1/events", None),
            ("GET", EVENT, None), ("PATCH", EVENT + "/status", {"state": "CLEARED"}),
            ("POST", "/api/v1/nodes/register", {"node_id": "NEW"}),
            ("DELETE", "/api/v1/nodes/NODE-01/key", None)]
NODE = [("POST", "/api/v1/events", event2()), ("POST", "/api/v1/nodes/heartbeat", heartbeat())]
WRONG = [{}, bearer(""), bearer("wrong"), bearer(ADMIN + "x"), bearer(ADMIN[:-1]),
         {"Authorization": ADMIN}, {"Authorization": f"Basic {ADMIN}"},
         bearer("x" * 6000), bearer("' OR '1'='1")]


@pytest.mark.parametrize("method, path, body", OPERATOR)
def test_operator_addresses_refuse_everyone_else(client, method, path, body):
    for headers in [*WRONG, bearer(KEY)]:
        answer = client.request(method, path, json=body, headers=headers)
        assert code(answer) == (401, "UNAUTHORIZED"), headers
    # The token is accepted in the header only.
    assert client.request(method, f"{path}?token={ADMIN}", json=body).status_code == 401


@pytest.mark.parametrize("method, path, body", NODE)
def test_node_addresses_refuse_everyone_else(client, method, path, body):
    for headers in [*WRONG, bearer(ADMIN)]:
        assert code(client.request(method, path, json=body, headers=headers)) == (
            401, "UNAUTHORIZED")
    assert code(client.request(method, path, json=body, headers=bearer(OTHER))) == (
        403, "WRONG_NODE")


def test_revoked_key_is_useless_even_for_a_replayed_request(client):
    key = client.post("/api/v1/nodes/register", json={"node_id": "BIKE-7"},
                      headers=ADMIN_AUTH).json()["key"]
    sent = event2(node_id="BIKE-7")
    assert send(client, sent, bearer(key)).status_code == 201
    client.delete("/api/v1/nodes/BIKE-7/key", headers=ADMIN_AUTH)
    assert code(send(client, sent, bearer(key))) == (401, "UNAUTHORIZED")
    new = client.post("/api/v1/nodes/register", json={"node_id": "BIKE-7"},
                      headers=ADMIN_AUTH).json()["key"]
    assert code(send(client, sent, bearer(key))) == (401, "UNAUTHORIZED")
    assert send(client, sent, bearer(new)).json()["result"] == "duplicate"


def test_a_node_cannot_touch_the_event_of_another(client):
    send(client, event2())
    for state in ("CLEARED", "RETRACTED", "CONFIRMED"):
        theft = event2(at=5, node_id="NODE-02", validation_state=state, latitude=10)
        assert code(send(client, theft, bearer(OTHER))) == (409, "EVENT_ID_IN_USE")
    assert len(nearby(client)["events"]) == 1


def test_replay_cannot_bring_back_a_hazard_closed_by_the_operator(client):
    first, renewed = event2(), event2(at=5)
    send(client, first)
    assert client.patch(EVENT + "/status", json={"state": "RETRACTED"},
                        headers=ADMIN_AUTH).status_code == 200
    assert send(client, first).json()["result"] == "duplicate"
    assert code(send(client, renewed)) == (409, "EVENT_CLOSED")
    assert nearby(client)["events"] == []


# --- What is sent in ---------------------------------------------------------

NASTY = ["' OR 1=1 --", "'; DROP TABLE events; --", '"; SELECT pg_sleep(9); --',
         "<script>alert(1)</script>", "%s %(x)s :latitude {0}", "\u202e\u0007\r\nX: y"]


@pytest.mark.parametrize("text", NASTY)
def test_text_is_stored_as_text(client, text):
    sent = event2(object_label=text, detector_version=text, evidence={text: text})
    assert send(client, sent).status_code == 201
    client.post("/api/v1/nodes/heartbeat", json=heartbeat(label=text), headers=AUTH)
    [found] = client.get("/api/v1/events", headers=ADMIN_AUTH).json()["events"]
    assert (found["object_label"], found["evidence"]) == (text, {text: text})
    [node] = client.get("/api/v1/nodes", headers=ADMIN_AUTH).json()["nodes"]
    assert node["label"] == text


@pytest.mark.parametrize("name", [*NASTY, "a b", "../x", "", "x" * 81, "N\n"])
def test_names_have_a_narrow_format(client, name):
    assert code(client.post("/api/v1/nodes/register", json={"node_id": name},
                            headers=ADMIN_AUTH)) == (422, "INVALID_PAYLOAD")
    assert send(client, event2(node_id=name)).status_code == 422


@pytest.mark.parametrize("name", ["%00", "%27%20OR%201%3D1", "%ff", "%0d%0aX", "x" * 3000])
def test_odd_names_in_an_address_are_not_a_database_fault(client, name):
    for method, path, body in [
            ("GET", f"/api/v1/events/{name}", None),
            ("PATCH", f"/api/v1/events/{name}/status", {"state": "CLEARED"}),
            ("DELETE", f"/api/v1/nodes/{name}/key", None)]:
        answer = client.request(method, path, json=body, headers=ADMIN_AUTH)
        assert answer.status_code in (404, 422), answer.text


@pytest.mark.parametrize("body", [
    b"", b"null", b"[]", b"{", b"\xff\xfe", b"[" * 16_000, b'{"latitude":' + b"9" * 15_000 + b"}",
    b'{"latitude":NaN,"longitude":0,"accuracy_m":1}',
    b'{"latitude":1e999,"longitude":0,"accuracy_m":1}',
    b'{"latitude":0,"longitude":0,"accuracy_m":1,"\\ud800":1}'])
def test_malformed_bodies_are_refused(client, body):
    for path, headers in [("/api/v1/events/nearby", {}), ("/api/v1/events", AUTH),
                          ("/api/v1/nodes/heartbeat", AUTH)]:
        answer = client.post(path, content=body,
                             headers={"Content-Type": "application/json"} | headers)
        assert answer.status_code in (400, 422), (path, answer.text)


@pytest.mark.parametrize("change", [
    {"pending_events": 10 ** 300}, {"processing_ms_p95": 1e308}, {"visibility_score": -1e308},
    {"sent_at": "0001-01-01T00:00:00+14:00"}, {"sent_at": "9999-12-31T23:59:59-14:00"},
    {"label": "\ud800"}])
def test_an_extreme_heartbeat_does_not_break_the_dashboard(client, change):
    answer = client.post("/api/v1/nodes/heartbeat", headers=AUTH | {
        "Content-Type": "application/json"}, content=json.dumps(heartbeat(**change)))
    assert answer.status_code in (201, 200, 422), answer.text
    assert client.get("/api/v1/nodes", headers=ADMIN_AUTH).status_code == 200


@pytest.mark.parametrize("change", [
    {"evidence": {"n": 10 ** 300}}, {"evidence": {"n": -1e308}}, {"location_accuracy_m": 1e308},
    {"object_label": "\ud800"}, {"observed_at": "0001-01-01T00:00:00+14:00"},
    {"expires_at": "9999-12-31T23:59:59-14:00"}])
def test_an_extreme_event_does_not_break_the_pages(client, change):
    answer = client.post("/api/v1/events", headers=AUTH | {
        "Content-Type": "application/json"}, content=json.dumps(event2(**change)))
    assert answer.status_code in (201, 410, 422), answer.text
    assert client.get("/api/v1/events", headers=ADMIN_AUTH).status_code == 200
    nearby(client)


# --- Headers, other sites, limits --------------------------------------------

def test_every_answer_has_the_security_headers(client):
    answers = [
        client.get("/"), client.get("/console"), client.get("/static/rider.js"),
        client.get("/nothing"), client.get("/api/v1/nodes"),
        client.post("/api/v1/events/nearby", json={}),
        client.post("/api/v1/events/nearby", content=b"x" * 20_000),
        client.post("/api/v1/events/nearby", content=iter([b"{}"])),
    ]
    assert [a.status_code for a in answers] == [200, 200, 200, 404, 401, 422, 413, 411]
    for answer in answers:
        assert not [h for h in HEADERS if h not in answer.headers], answer.request.url


def test_other_sites_are_never_allowed_to_read_answers(client):
    for method in ("GET", "POST", "OPTIONS"):
        answer = client.request(method, "/api/v1/nodes", headers=ADMIN_AUTH | {
            "Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
        assert not [h for h in answer.headers if h.startswith("access-control")]
        assert "set-cookie" not in answer.headers


def test_an_internal_fault_reveals_nothing(database, clock, monkeypatch, caplog):  # noqa: F811
    def broken(*_):
        raise RuntimeError("secret-detail 22.575123")
    monkeypatch.setattr(app_module, "match", broken)
    app = create_app(Settings({"NODE-01": KEY}, ADMIN, database), clock)
    with TestClient(app, raise_server_exceptions=False) as client:
        send(client, event2())
        answer = client.post("/api/v1/events/nearby", json=RIDER)
    assert code(answer) == (500, "INTERNAL_ERROR")
    assert not [h for h in HEADERS if h not in answer.headers]
    assert "RuntimeError" in str([vars(r) for r in caplog.records])
    logs = str([vars(r) for r in caplog.records if r.name != "asyncio"])
    assert "secret-detail" not in answer.text and "secret-detail" not in logs


def test_guessing_keys_is_limited_and_does_not_lock_out_the_owner(client):
    codes = [client.get("/api/v1/nodes", headers=bearer(f"guess-{i:020}")).status_code
             for i in range(130)]
    assert (codes[0], codes[-1]) == (401, 429)
    assert client.get("/api/v1/nodes", headers=ADMIN_AUTH).status_code == 200
    assert send(client, event2()).status_code == 201


def test_rider_requests_are_limited(client, clock):
    codes = [client.post("/api/v1/events/nearby", json=RIDER).status_code for _ in range(601)]
    assert (codes[599], codes[600]) == (200, 429)
    clock.now += 61
    assert client.post("/api/v1/events/nearby", json=RIDER).status_code == 200


@pytest.fixture
def server(tmp_path):
    """A real server, because the test client does not send raw requests."""
    app = create_app(Settings({"NODE-01": KEY}, ADMIN, str(tmp_path / "s.db")))
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(app, port=port, log_config=None))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    while not running.started:
        time.sleep(0.02)

    def ask(head: bytes, body: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
            connection.sendall(
                b"POST /api/v1/events/nearby HTTP/1.1\r\nHost: x\r\nConnection: close\r\n"
                b"Content-Type: application/json\r\n" + head + b"\r\n\r\n" + body)
            answer = b""
            while part := connection.recv(65_536):
                answer += part
        return answer
    yield ask
    running.should_exit = True
    thread.join(timeout=10)


def test_size_limit_cannot_be_avoided_with_a_chunked_body(server):
    body = json.dumps(RIDER).encode() + b" " * 60_000
    chunked = b"%x\r\n" % len(body) + body + b"\r\n0\r\n\r\n"
    assert server(b"Content-Length: 5\r\nTransfer-Encoding: chunked", chunked).startswith(
        b"HTTP/1.1 411")
    small = json.dumps(RIDER).encode()
    assert server(b"Content-Length: %d" % len(small), small).startswith(b"HTTP/1.1 200")


# --- Settings and logs -------------------------------------------------------

@pytest.mark.parametrize("keys", [
    f"NODE-01={KEY},NODE-01={OTHER}", f"={KEY}", f"NODE 1={KEY}", f"<b>={KEY}"])
def test_doubtful_node_keys_stop_the_start(monkeypatch, keys):
    monkeypatch.setenv("AVYUKT_NODE_KEYS", keys)
    monkeypatch.setenv("AVYUKT_ADMIN_TOKEN", ADMIN)
    with pytest.raises(ValueError) as problem:
        app_module.settings_from_environment()
    assert KEY not in str(problem.value) and OTHER not in str(problem.value)


@pytest.mark.parametrize("style", ["json", "text"])
def test_known_secrets_are_hidden_in_every_log_style(monkeypatch, capsys, style):
    root = logging.getLogger()
    before, level = root.handlers[:], root.level
    monkeypatch.setenv("AVYUKT_LOG_FORMAT", style)
    try:
        configure([KEY])
        logging.getLogger("x").error("failed with %s", KEY)
        try:
            raise ValueError(KEY)
        except ValueError:
            logging.getLogger("x").exception("again")
    finally:
        root.handlers[:] = before
        root.setLevel(level)
    text = capsys.readouterr().err
    assert "failed with ***" in text and KEY not in text



# --- Hazards of a revoked node -----------------------------------------------
# Replacing a key must not take true warnings away, so they stay unless the operator
# says that the node's reports are not to be trusted.

def register(client, name):
    return bearer(client.post("/api/v1/nodes/register", json={"node_id": name},
                              headers=ADMIN_AUTH).json()["key"])


def revoke(client, name, query=""):
    return client.delete(f"/api/v1/nodes/{name}/key{query}", headers=ADMIN_AUTH)


@pytest.mark.parametrize("query", ["", "?hazards=keep"])
def test_revoking_a_key_keeps_its_hazards_and_says_how_many(client, clock, query):
    key = register(client, "BIKE-7")
    send(client, event2(node_id="BIKE-7", ttl=600), key)
    assert revoke(client, "BIKE-7", query).json() == {
        "node_id": "BIKE-7", "result": "revoked", "hazards_live": 1, "hazards_retracted": 0}
    assert nearby(client)["events"][0]["alert"]
    clock.now += 601
    assert nearby(client)["events"] == []


def test_operator_can_withdraw_the_hazards_of_a_node_with_its_key(client):
    bad, good = register(client, "BIKE-7"), register(client, "BIKE-8")
    false_ones = [event2(node_id="BIKE-7", event_id=str(uuid.uuid4()), latitude=22.57 - i / 1000)
                  for i in range(3)]
    fault = event2(node_id="BIKE-7", event_id=str(uuid.uuid4()), event_type="node_health",
                   health_state="CLOCK_WRONG", object_label=None)
    over = event2(node_id="BIKE-7", event_id=str(uuid.uuid4()), validation_state="CLEARED")
    for item in [*false_ones, fault, over]:
        assert send(client, item, bad).status_code == 201
    true_one = event2(node_id="BIKE-8", event_id=str(uuid.uuid4()), latitude=22.5705)
    send(client, true_one, good)

    answer = revoke(client, "BIKE-7", "?hazards=retract").json()
    assert (answer["hazards_live"], answer["hazards_retracted"]) == (0, 3)
    assert [e["event_id"] for e in nearby(client)["events"]] == [true_one["event_id"]]
    states = {e["event_id"]: e for e in
              client.get("/api/v1/events", headers=ADMIN_AUTH).json()["events"]}
    for item in false_ones:
        found = states[item["event_id"]]
        assert found["state"] == "RETRACTED"
        assert [(s["state"], s["source"]) for s in found["history"]] == [
            ("CONFIRMED", "NODE"), ("RETRACTED", "OPERATOR")]
    assert states[fault["event_id"]]["state"] == "CONFIRMED"
    assert states[over["event_id"]]["state"] == "CLEARED"

    # The old key cannot bring them back, and a new key cannot reopen them.
    renewed = false_ones[0] | event2(
        at=5, node_id="BIKE-7", event_id=false_ones[0]["event_id"])
    assert send(client, renewed, bad).status_code == 401
    assert code(send(client, renewed, register(client, "BIKE-7"))) == (409, "EVENT_CLOSED")


def test_a_hazard_that_another_node_also_reports_stays(client):
    """Only the distrusted report goes. The independent one still warns riders."""
    bad, good = register(client, "BIKE-7"), register(client, "BIKE-8")
    send(client, event2(node_id="BIKE-7"), bad)
    send(client, event2(node_id="BIKE-8", event_id=str(uuid.uuid4())), good)
    assert nearby(client)["events"][0]["reports"] == 2
    revoke(client, "BIKE-7", "?hazards=retract")
    [left] = nearby(client)["events"]
    assert (left["reports"], left["alert"]) == (1, True)


def test_withdrawing_needs_the_operator_a_known_node_and_a_clear_word(client):
    key = register(client, "BIKE-7")
    send(client, event2(node_id="BIKE-7"), key)
    path = "/api/v1/nodes/BIKE-7/key?hazards=retract"
    for headers in ({}, key, AUTH):
        assert client.delete(path, headers=headers).status_code == 401
    assert code(revoke(client, "BIKE-7", "?hazards=all")) == (422, "INVALID_PAYLOAD")
    # A key from the settings cannot be revoked here, so nothing may change either.
    send(client, event2(event_id=str(uuid.uuid4()), latitude=22.571))
    assert code(revoke(client, "NODE-01", "?hazards=retract")) == (404, "NODE_NOT_FOUND")
    assert len(nearby(client)["events"]) == 2
