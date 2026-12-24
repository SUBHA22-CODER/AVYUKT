import io
import json
import logging
import re

from test_api import (  # noqa: F401
    ADMIN, AUTH, KEY, client, clock, event, nearby, send,
)

from avyukt_backend.logs import JsonFormatter


def test_logs_describe_requests_without_keys_or_rider_positions(client, caplog):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter([KEY, ADMIN]))
    root = logging.getLogger()
    root.addHandler(handler)
    caplog.set_level(logging.DEBUG)
    try:
        send(client, event())
        send(client, event(), {"Authorization": "Bearer wrong-key-123456789"})
        nearby(client, latitude=22.576123, longitude=88.361234)
        client.post("/api/v1/events/nearby", json={"latitude": 912.345, "longitude": 88.361234})
        client.get("/api/v1/events", headers={"Authorization": f"Bearer {ADMIN}"})
    finally:
        root.removeHandler(handler)
    text = stream.getvalue()
    # The time of a log line can look like a coordinate, for example 08:35:22.576.
    untimed = re.sub(r"T\d\d:\d\d:\d\d\.\d+", "", text)
    for private in (KEY, ADMIN, "wrong-key", "22.576", "88.361", "912.345"):
        assert private not in untimed
    entries = [json.loads(x) for x in text.splitlines()]
    requests = [(e["path"], e["status"]) for e in entries if e["message"] == "request"]
    assert ("/api/v1/events", 201) in requests
    assert ("/api/v1/events", 401) in requests
    assert ("/api/v1/events/nearby", 422) in requests
    stored = [e for e in entries if e["message"] == "event stored"]
    assert stored[0]["event_id"] == "E1" and stored[0]["result"] == "created"
