"""Boundary probes for the real loopback API, using isolated SQLite and catalog fixtures."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_http_workflow import QUEUE, ROOT, URL

from queue_analytics.api.app import create_app
from queue_analytics.settings import Settings, SettingsError

pytest_plugins = ("test_http_workflow",)


def _fixture(root: Path, **options: str) -> Iterator[TestClient]:
    env = {"QUEUE_ANALYTICS_DATA_DIR": str(root / "db"), **options}
    settings = Settings.from_env(env, root=ROOT)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as session:
        yield session


# Scenario [RUN-02] (docs/test-scenarios.md)
def test_catalog_missing_and_changed_clip_have_specific_errors(tmp_path: Path) -> None:
    directory = tmp_path / "samples"
    directory.mkdir()
    catalog = json.loads((ROOT / "samples/manifest.json").read_text(encoding="utf-8"))
    clip = catalog["clips"][0]
    manifest = directory / "manifest.json"
    manifest.write_text(json.dumps({"clips": [clip]}), encoding="utf-8")
    preview = f"{URL}/catalog/orderly/frame.jpg"
    for session in _fixture(tmp_path, QUEUE_ANALYTICS_SAMPLES_DIR=str(directory)):
        assert not session.get(f"{URL}/catalog").json()[0]["available"]
        saved = session.post(f"{URL}/queues", json=QUEUE).json()["id"]
        args = {"queueId": saved, "clipId": "orderly", "speed": 16}
        started = session.post(f"{URL}/queue-runs", json=args)
        assert started.status_code == 409
        assert started.json()["error"]["code"] == "source_unavailable"
        (directory / clip["file"]).write_bytes(b"incorrect media")
        refused = session.get(preview)
        assert refused.status_code == 422
        assert refused.json()["error"]["code"] == "unknown_sample"


def test_empty_or_corrupt_benchmark_is_surfaced(tmp_path: Path) -> None:
    artifact = tmp_path / "results.json"
    route = f"{URL}/evaluation/results"
    for session in _fixture(tmp_path, QUEUE_ANALYTICS_RESULTS_PATH=str(artifact)):
        response = session.get(route)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "evaluation_unavailable"
        artifact.write_text("{bad", encoding="utf-8")
        response = session.get(route)
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "evaluation_invalid"


def test_readiness_catalog_preview_config_and_failed_precondition(client: TestClient) -> None:
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    assert client.get(f"{URL}/catalog").json()[0]["id"] == "orderly"
    response = client.get(f"{URL}/catalog/orderly/frame.jpg")
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content.startswith(b"\xff\xd8")
    assert response.headers["cache-control"] == "no-store"
    assert client.post(f"{URL}/queues", json={**QUEUE, "timezone": "../Fake"}).status_code == 422
    queue = client.post(f"{URL}/queues", json=QUEUE).json()["id"]
    assert client.get(f"{URL}/queues").json()[0]["id"] == queue
    invalid = client.patch(f"{URL}/queues/{queue}", json=QUEUE, headers={"If-Match": 'W/"1"'})
    assert invalid.status_code == 400
    assert client.post(f"{URL}/queue-runs", json={"queueId": queue, "clipId": "empty"}).status_code == 409


# Scenario [SEC-02] (docs/test-scenarios.md)
def test_non_loopback_configuration_is_refused_and_malformed_values_are_named() -> None:
    for name, value in (
        ("QUEUE_ANALYTICS_HOST", "0.0.0.0"),
        ("QUEUE_ANALYTICS_PORT", "abc"),
        ("QUEUE_ANALYTICS_PORT", "0"),
        ("QUEUE_ANALYTICS_STALE_AFTER_SECONDS", "bad"),
        ("QUEUE_ANALYTICS_STALE_AFTER_SECONDS", "-1"),
    ):
        with pytest.raises(SettingsError, match=name):
            Settings.from_env({name: value})
    assert Settings.from_env({"QUEUE_ANALYTICS_HOST": "localhost"}).host == "localhost"
    assert Settings.from_env({"QUEUE_ANALYTICS_HOST": "::1"}).host == "::1"
