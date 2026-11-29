"""User journeys where a queue run cannot continue safely."""

import time

from fastapi.testclient import TestClient
from test_http_workflow import QUEUE, URL

pytest_plugins = ("test_http_workflow",)


def start(client: TestClient, source: str = "orderly", *, speed: int = 1) -> tuple[str, str]:
    queue = client.post(f"{URL}/queues", json={**QUEUE, "sourceId": source}).json()["id"]
    response = client.post(f"{URL}/queue-runs", json={"queueId": queue, "clipId": source, "speed": speed})
    assert response.status_code == 202
    return f"{URL}/queues/{queue}", f"{URL}/queue-runs/{response.json()['id']}"


def summary_when(client: TestClient, path: str, status: str) -> dict:
    end = time.monotonic() + 10
    while time.monotonic() < end:
        data = client.get(f"{path}/summary").json()
        if data["status"] == status:
            return data
        time.sleep(0.045)
    raise AssertionError(f"Run never reached {status}")


# Scenario [RUN-02] (docs/test-scenarios.md)
def test_uninstalled_model_is_refused_without_creating_run(client: TestClient) -> None:
    queue = client.post(f"{URL}/queues", json={**QUEUE, "detector": "yolox"}).json()["id"]
    refused = client.post(f"{URL}/queue-runs", json={"queueId": queue, "clipId": "orderly"})
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "model_unavailable"
    assert client.get(f"{URL}/queue-runs").json() == []


# Scenario [RUN-03] [CFG-05] (docs/test-scenarios.md)
def test_active_configuration_cannot_be_removed_and_stop_is_idempotent(client: TestClient) -> None:
    queue, path = start(client, speed=4)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if client.get(f"{path}/summary").json()["hasData"]:
            break
        time.sleep(.025)
    assert client.get(f"{path}/summary").json()["hasData"]
    assert client.delete(queue).status_code == 409
    assert client.post(f"{path}/stop").status_code == 200
    before = summary_when(client, path, "STOPPED")
    assert before["observedQueueLength"] is None
    assert before["freshness"] in {"stale", "unknown"}
    assert client.post(f"{path}/stop").status_code == 200
    assert client.get(f"{path}/summary").json() == before
    assert client.delete(queue).status_code == 204
    assert client.get(f"{path}/summary").status_code == 404


# Scenario [RUN-04] (docs/test-scenarios.md)
def test_third_active_run_is_refused_and_first_two_can_continue(client: TestClient) -> None:
    queue, first = start(client)
    _, second = start(client)
    third = client.post(f"{URL}/queue-runs", json={"queueId": queue.rsplit("/", 1)[1], "clipId": "orderly"})
    assert third.status_code == 429
    assert client.get(first).json()["status"] == client.get(second).json()["status"] == "RUNNING"


# Scenario [LEN-02] [DWL-02] (docs/test-scenarios.md)
def test_empty_clip_is_a_valid_zero_but_dwell_is_missing(client: TestClient) -> None:
    _, path = start(client, "empty", speed=32)
    completed = summary_when(client, path, "COMPLETED")
    assert completed["hasData"]
    assert completed["observedQueueLength"] == 0
    assert completed["sampleCount"] == 0
    assert completed["dwellSecondsP50"] is completed["dwellSecondsP90"] is None


# Scenario [LEN-02] (docs/test-scenarios.md)
def test_covered_clip_is_stale_and_contains_unknown_timeline(client: TestClient) -> None:
    _, path = start(client, "covered", speed=32)
    completed = summary_when(client, path, "COMPLETED")
    assert completed["unusableFrames"] >= 36
    results = client.get(f"{path}/timeline?from=6&to=7").json()
    assert results
    assert all(point["observedQueueLength"] is None for point in results)


# Scenario [EVA-02] (docs/test-scenarios.md)
def test_revisions_do_not_change_automated_events(client: TestClient) -> None:
    _, path = start(client, speed=32)
    summary_when(client, path, "COMPLETED")
    original = client.get(f"{path}/events").json()
    first = {"mediaSeconds": 2, "outcome": "ENTERED_QUEUE", "reason": "missed event in view"}
    assert client.post(f"{path}/annotations", json={**first, "mediaSeconds": 100}).status_code == 422
    posted = client.post(f"{path}/annotations", json=first)
    assert posted.status_code == 201
    item = f"{path}/annotations/{posted.json()['id']}"
    assert client.patch(item, json=first).status_code == 428
    revision = client.patch(item, headers={"If-Match": '"1"'}, json={**first, "reason": "new detail"})
    assert revision.json()["version"] == 2
    assert client.patch(item, headers={"If-Match": '"1"'}, json=first).status_code == 412
    assert client.get(f"{path}/events").json() == original
