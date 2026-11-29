"""Handled failures retain a correlation reference without echoing submitted data."""

import json
import logging

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from test_http_workflow import QUEUE, URL

from queue_analytics.api.guard import GuardMiddleware
from queue_analytics.logging_setup import JsonFormatter, configure

pytest_plugins = ("test_http_workflow",)


# Scenario [SEC-02] (docs/test-scenarios.md)
def test_received_bytes_bounded_independently_of_content_length() -> None:
    demo = FastAPI()

    @demo.post("/api/test")
    async def size(request: Request) -> dict[str, int]:
        return {"length": len(await request.body())}

    demo.add_middleware(
        GuardMiddleware,
        allowed_hosts=frozenset({"testserver"}),
        allowed_origins=frozenset(),
        max_body=32,
    )
    with TestClient(demo) as probe:
        malformed = probe.post("/api/test", headers={"Content-Length": "abc"})
        assert malformed.status_code == 400
        assert malformed.json()["error"]["code"] == "invalid_content_length"
        chunks = (chunk for chunk in (b'"' + b"x" * 25, b"y" * 25 + b'"'))
        overflow = probe.post("/api/test", content=chunks, headers={"Content-Type": "application/json"})
        assert overflow.status_code == 413
        assert overflow.json()["error"]["code"] == "payload_too_large"


# Scenario [SEC-01] (docs/test-scenarios.md)
def test_cross_site_fetch_without_origin_is_refused(client: TestClient) -> None:
    payload = client.post(f"{URL}/queues", json=QUEUE, headers={"Sec-Fetch-Site": "cross-site"})
    assert payload.status_code == 403
    assert payload.json()["error"]["code"] == "origin_not_allowed"
    assert client.get(f"{URL}/queues").json() == []


def test_log_formatter_excludes_body_exception_details_and_unlisted_fields() -> None:
    log = logging.getLogger("queue_analytics")
    previous = log.handlers[:], log.level, log.propagate
    try:
        configure()
        [handler] = log.handlers
        assert isinstance(handler.formatter, JsonFormatter)
        record = log.makeRecord(
            log.name, logging.WARNING, "unit", 10, "request failed", (),
            (ValueError, ValueError("private test input"), None),
            extra={"body": "private test input", "correlationId": "fixture-cid", "status": 500},
        )
        output = handler.format(record)
        parsed = json.loads(output)
        assert parsed["correlationId"] == "fixture-cid"
        assert parsed["error"] == "ValueError"
        assert parsed["status"] == 500
        assert "private test input" not in output
        record.exc_info = None
        assert "error" not in json.loads(handler.format(record))
        record.exc_info = (None, None, None)
        assert json.loads(handler.format(record))["error"] == "error"
    finally:
        log.handlers[:], log.level, log.propagate = previous
