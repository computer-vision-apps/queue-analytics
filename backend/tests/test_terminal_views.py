"""Terminal streams and evaluation use the same stored outcomes as the historical read model."""

import json

from fastapi.testclient import TestClient
from test_http_workflow import URL
from test_run_failures import start, summary_when

pytest_plugins = ("test_http_workflow",)


# Scenario [OV-04] [EVA-01] [HIS-01] (docs/test-scenarios.md)
def test_terminal_stream_and_truth_match_summary_contract(client: TestClient) -> None:
    _queue, path = start(client, speed=32)
    completed = summary_when(client, path, "COMPLETED")
    assert client.get(path + "/preview.jpg").content.startswith(b"\xff\xd8")
    with client.stream("GET", path + "/stream") as terminal:
        assert terminal.headers["content-type"].startswith("text/event-stream")
        assert terminal.headers["cache-control"] == "no-store"
        data = [line.removeprefix("data: ") for line in terminal.iter_lines() if line.startswith("data: ")]
    assert len(data) == 1
    assert json.loads(data[0]) == completed
    truth = client.get(path + "/evaluation").json()
    assert "actor" not in str(truth)
    assert [point["outcome"] for point in truth["events"]] == [
        "ENTERED_QUEUE",
        "REACHED_SERVICE",
        "ENTERED_QUEUE",
        "REACHED_SERVICE",
    ]
    evaluation = client.get(URL + "/evaluation/results").json()
    assert {row["split"] for row in evaluation["scenes"]} >= {"tuning", "held-out"}
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
