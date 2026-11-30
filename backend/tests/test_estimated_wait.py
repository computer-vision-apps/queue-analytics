"""Unit and API checks for Little's law estimated wait calculation and steady-state hiding rules."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_http_workflow import URL
from test_run_failures import start, summary_when

from queue_analytics.domain.summary import estimate_wait

pytest_plugins = ("test_http_workflow",)


def test_estimate_wait_steady_state_and_guard_reasons() -> None:
    steady = estimate_wait("live", 4, 60.0, [5.0, 20.0, 35.0, 50.0], window_seconds=60.0)
    assert steady.wait_seconds == pytest.approx(60.0)
    assert steady.arrival_rate_per_minute == pytest.approx(4.0)
    assert steady.reason is None

    empty_line = estimate_wait("final", 0, 30.0, [5.0, 15.0], window_seconds=60.0)
    assert empty_line.wait_seconds == pytest.approx(0.0)
    assert empty_line.reason is None

    no_arrivals = estimate_wait("live", 2, 120.0, [5.0], window_seconds=60.0)
    assert no_arrivals.wait_seconds is None
    assert no_arrivals.reason == "low_arrival_rate"

    stale = estimate_wait("stale", 3, 60.0, [10.0, 20.0], window_seconds=60.0)
    assert stale.wait_seconds is None
    assert stale.reason == "stale"

    zero_span = estimate_wait("live", 0, 0.0, [], window_seconds=60.0)
    assert zero_span.wait_seconds is None
    assert zero_span.reason == "insufficient_window"


def test_http_summary_exposes_estimated_wait_or_hiding_reason(client: TestClient) -> None:
    _, empty_path = start(client, "empty", speed=32)
    empty_done = summary_when(client, empty_path, "COMPLETED")
    assert empty_done["estimatedWaitSeconds"] is None
    assert empty_done["waitReason"] == "low_arrival_rate"
    assert empty_done["arrivalRatePerMinute"] == pytest.approx(0.0)

    q = client.post(
        f"{URL}/queues",
        json={
            "sourceId": "orderly",
            "name": "Wait window QA",
            "timezone": "UTC",
            "detector": "frozen",
            "waitWindowSeconds": 30.0,
            "roiPolygon": [
                {"x": 0.24, "y": 0.53},
                {"x": 0.80, "y": 0.53},
                {"x": 0.80, "y": 0.92},
                {"x": 0.24, "y": 0.92},
            ],
            "exitLine": {"a": {"x": 0.80, "y": 0.52}, "b": {"x": 0.80, "y": 0.93}, "serviceSide": "left"},
        },
    ).json()
    started = client.post(f"{URL}/queue-runs", json={"queueId": q["id"], "clipId": "orderly", "speed": 32}).json()
    done = summary_when(client, f"{URL}/queue-runs/{started['id']}", "COMPLETED")
    assert done["waitWindowSeconds"] == pytest.approx(30.0)
    assert done["arrivalRatePerMinute"] > 0
    assert done["estimatedWaitSeconds"] == pytest.approx(0.0)
