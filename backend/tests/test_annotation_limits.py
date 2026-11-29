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
