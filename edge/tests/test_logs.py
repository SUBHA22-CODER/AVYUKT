import json
import logging
from pathlib import Path

import avyukt_backend.logs
import avyukt_edge.logs
from avyukt_edge.logs import JsonFormatter

KEY = "node-key-0123456789"


def line(message, *args, secrets=(KEY,), exc_info=None, **extra):
    record = logging.LogRecord("avyukt", logging.WARNING, "f", 1, message, args, exc_info)
    record.__dict__.update(extra)
    text = JsonFormatter(secrets).format(record)
    assert "\n" not in text
    return json.loads(text)


def test_one_json_object_with_named_values():
    entry = line("event %s", "sent", event_id="E", status=201)
    assert (entry["level"], entry["message"]) == ("WARNING", "event sent")
    assert (entry["event_id"], entry["status"]) == ("E", 201)
    assert entry["time"].endswith("+00:00")


def test_secrets_are_hidden_everywhere():
    try:
        raise ValueError(f"bad {KEY}")
    except ValueError as error:
        info = (type(error), error, error.__traceback__)
    entry = line(f"header Bearer {KEY}", exc_info=info, url=f"http://h/?k={KEY}")
    assert KEY not in json.dumps(entry)
    assert "ValueError" in entry["exception"]


def test_empty_secret_does_not_destroy_the_message():
    assert line("hello", secrets=("", None))["message"] == "hello"


def test_values_that_are_not_json_do_not_break_logging():
    assert line("x", path=Path("a"))["path"] == "a"


def test_both_programs_use_the_same_formatter():
    """They are installed separately, so the file is copied. Keep the copies equal."""
    edge, backend = (Path(m.__file__).read_text(encoding="utf-8")
                     for m in (avyukt_edge.logs, avyukt_backend.logs))
    assert edge == backend
