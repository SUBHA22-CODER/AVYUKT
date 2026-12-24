"""Structured logs: one JSON object per line, with known secrets removed.

Never pass rider positions or request bodies to a log call.
This file is identical in the edge and backend programs; a test checks that.
"""

import json
import logging
import os
from datetime import datetime, timezone

_STANDARD = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    def __init__(self, secrets=()):
        super().__init__()
        self._secrets = [secret for secret in secrets if secret]

    def format(self, record):
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(
                timespec="milliseconds"),
            "level": record.levelname, "logger": record.name,
            "message": record.getMessage(),
        }
        entry |= {k: v for k, v in record.__dict__.items() if k not in _STANDARD}
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return self._hide(json.dumps(entry, default=str))

    def _hide(self, text):
        for secret in self._secrets:
            # The text is already JSON, so look for the secret as JSON writes it.
            text = text.replace(json.dumps(secret)[1:-1], "***")
        return text


def configure(secrets=()) -> None:
    """Log to stderr. AVYUKT_LOG_FORMAT=text gives short lines for a terminal."""
    handler = logging.StreamHandler()
    if os.environ.get("AVYUKT_LOG_FORMAT", "json") == "json":
        handler.setFormatter(JsonFormatter(secrets))
    else:
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
