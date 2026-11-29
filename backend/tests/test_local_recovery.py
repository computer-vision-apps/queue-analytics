"""A controlled shutdown and resume exercise the same run snapshot over two app lifetimes."""

from pathlib import Path

from fastapi.testclient import TestClient
from test_http_workflow import ROOT
from test_run_failures import start, summary_when

from queue_analytics.api.app import create_app
from queue_analytics.settings import Settings


# Scenario [REL-01] [OV-03] (docs/test-scenarios.md)
def test_shutdown_and_resume_preserve_events_and_snapshot(tmp_path: Path) -> None:
    settings = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path)}, root=ROOT)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as first:
        _queue, path = start(first, speed=4)
        assert first.get(path + "/summary").json()["status"] == "RUNNING"
        baseline_version = first.get(path).json()["configVersion"]
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as second:
        assert second.get(path).json()["status"] == "INTERRUPTED"
        assert second.post(path + "/resume").status_code == 202
        completed = summary_when(second, path, "COMPLETED")
        assert completed["configVersion"] == baseline_version
        assert completed["joinCount"] == completed["departCount"]["reachedService"] == 2
        events = second.get(path + "/events").json()["items"]
        assert len(events) == len({item["eventId"] for item in events}) == 4
