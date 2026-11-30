"""Annotation revisions are bounded and never write into an active or missing run."""

import pytest
from fastapi.testclient import TestClient
from test_run_failures import start, summary_when

from queue_analytics.api import evaluation

pytest_plugins = ("test_http_workflow",)


# Scenario [EVA-02] (docs/test-scenarios.md)
def test_active_run_and_exhausted_annotation_capacity_are_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, path = start(client, speed=4)
    body = {"mediaSeconds": 1, "outcome": "ENTERED_QUEUE", "reason": "Review the first join"}
    assert client.post(path + "/annotations", json=body).status_code == 409
    assert client.post(path + "/stop").status_code == 200
    summary_when(client, path, "STOPPED")
    missing = path + "/annotations/" + "1" * 32
    assert client.patch(missing, json=body, headers={"If-Match": '"1"'}).status_code == 404
    assert client.post(path + "/annotations", json=body).status_code == 201
    monkeypatch.setattr(evaluation, "_MAX_ANNOTATIONS", 1)
    refused = client.post(path + "/annotations", json=body)
    assert refused.status_code == 429
    assert len(client.get(path + "/annotations").json()) == 1


def test_ground_truth_lengths_enforce_running_state_limits_and_updates(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, path = start(client, speed=4)
    assert client.put(path + "/ground-truth/2", json={"second": 2, "length": 3}).status_code == 409
    assert client.delete(path + "/ground-truth/2").status_code == 409
    assert client.post(path + "/stop").status_code == 200
    summary_when(client, path, "STOPPED")

    assert client.put(path + "/ground-truth/2", json={"second": 3, "length": 1}).status_code == 422
    created = client.put(path + "/ground-truth/2", json={"second": 2, "length": 3})
    assert created.status_code == 201
    assert created.json()["length"] == 3

    updated = client.put(path + "/ground-truth/2", json={"second": 2, "length": 4})
    assert updated.status_code == 200
    assert updated.json()["length"] == 4

    monkeypatch.setattr(evaluation, "_MAX_LENGTH_ANNOTATIONS", 1)
    assert client.put(path + "/ground-truth/5", json={"second": 5, "length": 2}).status_code == 429
    assert [item["second"] for item in client.get(path + "/ground-truth").json()] == [2]
    assert client.delete(path + "/ground-truth/2").status_code == 204
    assert client.get(path + "/ground-truth").json() == []
