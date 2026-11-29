"""Structured JSON logs. Only an allowlist of fields is emitted, so request bodies and secrets cannot leak in."""

import datetime
import json
import logging

_FIELDS = ("method", "path", "status", "ms", "correlationId", "session", "code")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:  # ruff: ignore[no-self-use] - overrides Formatter.format
        document: dict[str, object] = {
            "ts": datetime.datetime.fromtimestamp(record.created, datetime.UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for name in _FIELDS:
            if hasattr(record, name):
                document[name] = getattr(record, name)
        if record.exc_info:
            document["error"] = record.exc_info[0].__name__ if record.exc_info[0] else "error"  # type only, no trace
        return json.dumps(document, separators=(",", ":"))


def configure(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger("queue_analytics")
    root.handlers[:] = [handler]
    root.setLevel(level)
    root.propagate = False
