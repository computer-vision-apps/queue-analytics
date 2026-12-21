"""Unit and API checks for Little's law estimated wait calculation and steady-state hiding rules."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_http_workflow import URL
from test_run_failures import start, summary_when

from queue_analytics.domain import summary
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


def test_forecast_requires_recent_balanced_throughput() -> None:
    def forecast(length: int, joins: list[float], tills: list[float]) -> summary.WaitEstimate:
        return summary.forecast_wait("live", length, 60, summary.WaitHistory(joins, tills))

    steady = forecast(4, [5, 20, 35, 50], [10, 25, 40, 55])
    assert steady.wait_seconds == 60
    assert forecast(0, [5, 20, 35, 50], [10, 25, 40, 55]).wait_seconds == 0
    assert forecast(0, [], []).reason == "low_arrival_rate"
    assert forecast(2, [5, 20, 35, 50], [10]).reason == "low_till_throughput"
    assert forecast(5, [5, 20, 35, 45, 50], [10, 25]).reason == "unsteady_flow"
    assert forecast(1, [5, 20], [10, 25, 30, 40]).reason == "unsteady_flow"
    assert forecast(2, [5], [10, 25]).reason == "low_arrival_rate"
    assert forecast(4, [5, 20, 35, 50, 61], [10, 25, 40, 55, 61, 62, 63]) == steady
    clipped = summary.forecast_wait("live", 1, 30, summary.WaitHistory([22, 25], [23, 28], 20))
    assert clipped.wait_seconds == 5


def test_forecast_respects_the_window_origin_freshness_and_arrival_floor() -> None:
    no_headcount = summary.forecast_wait("live", None, 60, summary.WaitHistory([50, 55], [51, 57]))
    assert (no_headcount.reason, no_headcount.arrival_rate_per_minute) == ("stale", None)
    no_clock = summary.forecast_wait("live", 2, None, summary.WaitHistory([50, 55], [51, 57]))
    assert no_clock.reason == "stale"
    no_history = summary.forecast_wait("live", 2, 10, summary.WaitHistory([8, 9], [8, 9], 10))
    assert no_history.reason == "insufficient_window"
    boundary = summary.forecast_wait(
        "live", 1, 20, summary.WaitHistory([9.9, 10, 18, 20.1], [8, 10, 19, 20.1]), window_seconds=10,
    )
    assert (boundary.wait_seconds, boundary.arrival_rate_per_minute) == (5, 12)
    sparse = summary.forecast_wait("live", 2, 300, summary.WaitHistory([80, 200], [90, 230]), window_seconds=300)
    assert (sparse.reason, sparse.arrival_rate_per_minute) == ("low_arrival_rate", 0.4)
    assert summary.forecast_wait("live", 2, 60, summary.WaitHistory([20, 40])).reason == "low_till_throughput"
