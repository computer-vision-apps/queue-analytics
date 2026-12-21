"""Unit and API boundary tests for M7 public demo mode, guards, rate limits, concurrency, and TTL expiry."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_http_workflow import QUEUE, ROOT, URL

from queue_analytics.api.app import create_app
from queue_analytics.catalog import Catalog
from queue_analytics.domain.engine import Outcome, Transition
from queue_analytics.service.demo_limits import DemoLimiter
from queue_analytics.settings import Settings, SettingsError
from queue_analytics.store.db import Database
from queue_analytics.store.repo import Repository

pytest_plugins = ("test_http_workflow",)


def _tiny_mp4_bytes(frames: int = 8) -> bytes:
    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
        target = Path(tmp.name)
    try:
        writer = cv2.VideoWriter(str(target), cv2.VideoWriter.fourcc(*"mp4v"), 8.0, (128, 96))
        for i in range(frames):
            img = np.full((96, 128, 3), 80 + i * 2, dtype=np.uint8)
            writer.write(img)
        writer.release()
        return target.read_bytes()
    finally:
        target.unlink(missing_ok=True)


def test_demo_mode_settings_and_loopback_separation(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="QUEUE_ANALYTICS_MODE"):
        Settings.from_env({"QUEUE_ANALYTICS_MODE": "staging"})

    demo = Settings.from_env({"QUEUE_ANALYTICS_MODE": "demo", "QUEUE_ANALYTICS_HOST": "0.0.0.0"})
    assert demo.mode == "demo"
    assert demo.host == "0.0.0.0"
    assert demo.demo_ttl_seconds == 1800
    assert demo.video_limits.max_duration_s == 120
    assert "queue-analytics-demo" in str(demo.data_dir)

    local = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path)})
    assert local.mode == "local"

    extra = tmp_path / "extra"
    extra.mkdir()
    (extra / "manifest.json").write_text('{"clips": []}', encoding="utf-8")
    merged = Catalog.load(ROOT / "samples", extra_dir=extra)
    assert merged.clips
    rel = Settings.from_env(
        {"QUEUE_ANALYTICS_MODE": "demo", "QUEUE_ANALYTICS_DEMO_CLIPS_DIR": "data/real_clips"},
        root=ROOT,
    )
    assert rel.demo_clips_dir == ROOT / "data" / "real_clips"


def test_demo_limiter_eviction_rate_window_and_concurrency() -> None:
    limiter = DemoLimiter(rate_limit_requests=2, rate_limit_window_seconds=0.5, max_concurrent_uploads=1)
    for i in range(1030):
        assert limiter.check_rate(f"client_{i}") is None

    assert limiter.acquire_upload("hot") is None
    assert limiter.acquire_upload("other") == 2
    limiter.release_upload()
    limiter.release_upload()
    assert limiter.acquire_upload("hot") is None
    limiter.release_upload()
    retry = limiter.acquire_upload("hot")
    assert retry is not None
    assert retry >= 1
    assert limiter.should_purge(interval_seconds=60.0) is True
    assert limiter.should_purge(interval_seconds=60.0) is False


def test_demo_mode_endpoints_rate_limit_retry_after_and_proxy_origin(tmp_path: Path) -> None:
    env: dict[str, Any] = {
        "QUEUE_ANALYTICS_MODE": "demo",
        "QUEUE_ANALYTICS_HOST": "0.0.0.0",
        "QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "demo_db"),
        "QUEUE_ANALYTICS_DEMO_RATE_LIMIT_REQUESTS": "2",
        "QUEUE_ANALYTICS_DEMO_RATE_LIMIT_WINDOW_SECONDS": "60",
        "QUEUE_ANALYTICS_DEMO_TTL_SECONDS": "60",
        "QUEUE_ANALYTICS_DEMO_MAX_CLIP_SECONDS": "120",
        "QUEUE_ANALYTICS_DEMO_UPLOADS": "1",
    }
    settings = Settings.from_env(env, root=ROOT)
    video_bytes = _tiny_mp4_bytes(8)

    with TestClient(create_app(settings), base_url="https://demo.example.com") as client:
        meta = client.get(f"{URL}/meta")
        assert meta.status_code == 200
        assert meta.json()["mode"] == "demo"
        assert meta.json()["banner"] is True
        assert meta.json()["webcamEnabled"] is False

        bad_host = client.get(f"{URL}/meta", headers={"Host": "bad host"})
        assert bad_host.status_code == 403
        assert bad_host.json()["error"]["code"] == "host_not_allowed"

        cross_origin = client.post(
            f"{URL}/queues",
            json=QUEUE,
            headers={"Origin": "https://evil.example.org"},
        )
        assert cross_origin.status_code == 403

        assert client.post(f"{URL}/session").status_code == 200
        up1 = client.post(
            f"{URL}/uploads",
            content=video_bytes,
            headers={"Content-Type": "video/mp4", "Origin": "https://demo.example.com"},
        )
        assert up1.status_code == 201
        clip_id = up1.json()["id"]

        queue = client.post(f"{URL}/queues", json={**QUEUE, "sourceId": clip_id}).json()
        run_resp = client.post(f"{URL}/queue-runs", json={"queueId": queue["id"], "clipId": clip_id, "speed": 32})
        assert run_resp.status_code == 202
        run_id = run_resp.json()["id"]

        limited = client.post(f"{URL}/uploads", content=video_bytes, headers={"Content-Type": "video/mp4"})
        assert limited.status_code == 429
        assert int(limited.headers["retry-after"]) >= 1

        limited_run = client.post(
            f"{URL}/queue-runs",
            json={"queueId": queue["id"], "clipId": clip_id, "speed": 32},
        )
        assert limited_run.status_code == 429
        assert int(limited_run.headers["retry-after"]) >= 1

        for _ in range(40):
            if client.get(f"{URL}/queue-runs/{run_id}").json()["status"] == "COMPLETED":
                break
            time.sleep(0.05)
        assert client.delete(f"{URL}/queue-runs/{run_id}").status_code == 204
        assert client.get(f"{URL}/catalog/{clip_id}/frame.jpg").status_code == 422


def test_demo_duration_cpu_caps_and_ttl_purge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = Database(tmp_path / "ttl.sqlite3")
    db.migrate()
    repo = Repository(db)
    qid = repo.create_queue('{"sourceId":"orderly"}', 10, owner="departed-visitor")
    qrow = repo.queue(qid, owner="departed-visitor")
    run_id = repo.create_run(qrow, "hash", 1.0, limit=10)
    repo.finish(run_id, "COMPLETED", events=(Transition(1, Outcome.ENTERED_QUEUE, 1, 1.0, 0.9),))
    with db.connect() as conn:
        conn.execute("UPDATE queue_runs SET ended=? WHERE id=?", (time.time() - 120.0, run_id))
    assert repo.purge_expired(30.0, clear_orphans=True) == 1
    assert repo.list_runs(10, 0, owner="departed-visitor") == []
    assert repo.list_queues(10, 0, owner="departed-visitor") == []

    env = {
        "QUEUE_ANALYTICS_MODE": "demo",
        "QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "cap_db"),
        "QUEUE_ANALYTICS_DEMO_MAX_CLIP_SECONDS": "1",
        "QUEUE_ANALYTICS_DEMO_MAX_CPU_SECONDS": "0.2",
    }
    cap_settings = Settings.from_env(env, root=ROOT)
    with TestClient(create_app(cap_settings), base_url="http://127.0.0.1:8020") as client:
        client.post(f"{URL}/session")
        qid2 = client.post(f"{URL}/queues", json={**QUEUE, "sourceId": "orderly", "detector": "frozen"}).json()["id"]
        over_dur = client.post(f"{URL}/queue-runs", json={"queueId": qid2, "clipId": "orderly", "speed": 16})
        assert over_dur.status_code == 429
        assert int(over_dur.headers["retry-after"]) >= 1

    ticks = iter([1.0, 2.0, 2.0, 2.0])
    monkeypatch.setattr("queue_analytics.service.runner.time.thread_time", lambda: next(ticks, 5.0))
    cpu_settings = Settings.from_env(
        {
            "QUEUE_ANALYTICS_MODE": "demo",
            "QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "cpu_db"),
            "QUEUE_ANALYTICS_DEMO_MAX_CPU_SECONDS": "0.2",
        },
        root=ROOT,
    )
    with TestClient(create_app(cpu_settings), base_url="http://127.0.0.1:8020") as client:
        client.post(f"{URL}/session")
        qid3 = client.post(f"{URL}/queues", json={**QUEUE, "sourceId": "orderly", "detector": "frozen"}).json()["id"]
        run_resp3 = client.post(f"{URL}/queue-runs", json={"queueId": qid3, "clipId": "orderly", "speed": 32})
        run_id3 = run_resp3.json()["id"]
        for _ in range(40):
            body = client.get(f"{URL}/queue-runs/{run_id3}/summary").json()
            if body["status"] != "RUNNING":
                break
            time.sleep(0.05)
        assert body["status"] == "FAILED"
        assert body["errorCode"] == "limit_reached"
