"""Real SQLite and FastAPI contract probes with synthetic catalog data."""

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from queue_analytics.api.app import create_app
from queue_analytics.settings import Settings

ROOT = Path(__file__).resolve().parents[2]
URL = "/api/v1"
QUEUE = {
    "sourceId": "orderly",
    "name": "=1+1",
    "timezone": "UTC",
    "roiPolygon": [{"x": 0.24, "y": 0.53}, {"x": 0.80, "y": 0.53}, {"x": 0.80, "y": 0.92}, {"x": 0.24, "y": 0.92}],
    "exitLine": {"a": {"x": 0.80, "y": 0.52}, "b": {"x": 0.80, "y": 0.93}, "serviceSide": "left"},
    "detector": "frozen",
}


@pytest.fixture
def client(tmp_path: Path):
    settings = Settings.from_env(
        {"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path), "QUEUE_ANALYTICS_MODEL_PATH": str(tmp_path / "missing.onnx")},
        root=ROOT,
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as client:
        yield client


# Scenario [CFG-01] [CFG-02] [CFG-03] [CFG-04] (docs/test-scenarios.md)
def test_geometry_and_concurrent_etag(client: TestClient) -> None:
    assert client.post(f"{URL}/queues", json={**QUEUE, "roiPolygon": wrong_polygon()}).status_code == 422
    assert (
        client.post(
            f"{URL}/queues",
            json={**QUEUE, "exitLine": {"a": {"x": 0.8, "y": 0.4}, "b": {"x": 0.8, "y": 0.4}, "serviceSide": "left"}},
        ).status_code
        == 422
    )
    created = client.post(f"{URL}/queues", json=QUEUE)
    assert created.status_code == 201
    path = f"{URL}/queues/{created.json()['id']}"
    assert client.patch(path, json=QUEUE).status_code == 428
    headers = {"If-Match": created.headers["etag"]}
    changed = client.patch(path, json={**QUEUE, "name": "Updated"}, headers=headers)
    assert changed.json()["version"] == 2
    assert client.patch(path, json=QUEUE, headers=headers).status_code == 412


def wrong_polygon():
    return [{"x": 0, "y": 0}, {"x": 1, "y": 1}, {"x": 1, "y": 0}, {"x": 0, "y": 1}]


# Scenario [RUN-01] [HIS-01] [HIS-02] [SEC-03] (docs/test-scenarios.md)
def test_full_run_and_aggregate_export(client: TestClient) -> None:
    queue = client.post(f"{URL}/queues", json=QUEUE).json()
    started = client.post(f"{URL}/queue-runs", json={"queueId": queue["id"], "clipId": "orderly", "speed": 32})
    assert started.status_code == 202
    path = f"{URL}/queue-runs/{started.json()['id']}"
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        summary = client.get(f"{path}/summary").json()
        if summary["status"] != "RUNNING":
            break
        time.sleep(0.08)
    assert summary["status"] == "COMPLETED"
    assert summary["estimated"] is True
    assert summary["joinCount"] == 2
    assert summary["departCount"]["reachedService"] == 2
    assert summary["sampleCount"] == 2
    assert client.get(f"{path}/timeline?from=4&to=2").status_code == 422
    points = client.get(f"{path}/timeline?from=1&to=3").json()
    assert points
    assert all(1 <= p["mediaSeconds"] <= 3 for p in points)
    result = client.get(f"{path}/events?limit=1").json()
    assert len(result["items"]) == 1
    assert result["next"] is not None
    assert "trackId" not in str(result)
    csv = client.get(f"{path}/export.csv")
    assert csv.status_code == 200
    assert "'=1+1" in csv.text
    assert "track" not in csv.text.splitlines()[0]


# Scenario [SEC-01] [SEC-02] (docs/test-scenarios.md)
def test_loopback_guard_rejects_foreign_requests(client: TestClient) -> None:
    foreign = client.get(f"{URL}/queues", headers={"Host": "invalid.test"})
    assert foreign.status_code == 403
    assert foreign.json()["error"]["correlationId"]
    assert client.get(f"{URL}/queues", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post(f"{URL}/queues", json=QUEUE, headers={"Origin": "http://invalid.test"}).status_code == 403
    assert client.post(f"{URL}/queues", content="x" * 65_537).status_code in {413, 415}
    assert client.post(f"{URL}/queues", content="{}").status_code == 415


def test_default_detector_is_yolox_and_stride_applies(client: TestClient) -> None:
    defaulted = {k: v for k, v in QUEUE.items() if k != "detector"}
    created_default = client.post(f"{URL}/queues", json=defaulted)
    assert created_default.status_code == 201
    assert created_default.json()["detector"] == "yolox"
    assert created_default.json()["tracker"] == "bytetrack"

    strided = client.post(f"{URL}/queues", json={**QUEUE, "tracker": "sort", "nmsIou": 0.5, "frameStride": 3})
    assert strided.status_code == 201
    started = client.post(f"{URL}/queue-runs", json={"queueId": strided.json()["id"], "clipId": "orderly", "speed": 32})
    assert started.status_code == 202
    path = f"{URL}/queue-runs/{started.json()['id']}"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        result = client.get(f"{path}/summary").json()
        if result["status"] != "RUNNING":
            break
        time.sleep(0.05)
    assert result["status"] == "COMPLETED"
    assert result["latencyMsP50"] is not None
    assert result["latencyMsP95"] >= result["latencyMsP50"] >= 0
