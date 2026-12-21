"""Real HTTP tests for streamed video upload bounds, first usable frame selection, and ephemeral overlays."""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import AsyncIterator
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from queue_analytics.api.app import create_app
from queue_analytics.catalog import Catalog, CatalogError
from queue_analytics.domain.engine import Outcome, Transition
from queue_analytics.service.config import Coordinate, ExitLine, QueueConfig
from queue_analytics.service.runner import Runners
from queue_analytics.settings import Settings
from queue_analytics.store.db import Database
from queue_analytics.store.repo import Repository
from queue_analytics.vision.decode import DecodeError, VideoLimits
from queue_analytics.vision.uploads import UploadStore, UploadTooLargeError, first_usable_frame, stream_to_file

ROOT = Path(__file__).resolve().parents[2]
URL = "/api/v1"


def _make_portrait_mp4(path: Path, *, dark_prefix: int = 3, usable_frames: int = 8) -> bytes:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), 10.0, (180, 320))
    for _ in range(dark_prefix):
        writer.write(np.zeros((320, 180, 3), dtype=np.uint8))
    for step in range(usable_frames):
        frame = np.full((320, 180, 3), 130, dtype=np.uint8)
        y = 30 + step * 18
        cv2.rectangle(frame, (50, y), (110, min(y + 70, 310)), (20, 20, 20), -1)
        writer.write(frame)
    writer.release()
    return path.read_bytes()


def test_invalid_uploads_are_refused(tmp_path: Path) -> None:
    settings = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "data")}, root=ROOT)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as client:
        bad = client.post(
            f"{URL}/uploads",
            content=b"not-a-valid-video-container-bytes",
            headers={"Content-Type": "video/mp4"},
        )
        assert bad.status_code == 422
        assert bad.json()["error"]["code"] == "invalid_media"
        wrong_type = client.post(f"{URL}/uploads", content=b"hello", headers={"Content-Type": "text/plain"})
        assert wrong_type.status_code == 415
        assert client.post(f"{URL}/uploads", content=b"", headers={"Content-Type": "video/mp4"}).status_code == 422


def test_streamed_upload_and_ephemeral_overlay_lifecycle(tmp_path: Path) -> None:
    payload = _make_portrait_mp4(tmp_path / "portrait.mp4", usable_frames=18)
    settings = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "data")}, root=ROOT)

    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as client:
        uploaded = client.post(f"{URL}/uploads", content=payload, headers={"Content-Type": "video/mp4"})
        assert uploaded.status_code == 201
        clip = uploaded.json()
        assert clip["id"].startswith("up_")
        assert clip["width"] == 180
        assert clip["height"] == 320
        assert clip["split"] == "uploaded"

        # First usable frame skips the 3 initial black frames.
        thumb = client.get(f"{URL}/catalog/{clip['id']}/frame.jpg")
        assert thumb.status_code == 200
        decoded = cv2.imdecode(np.frombuffer(thumb.content, np.uint8), cv2.IMREAD_COLOR)
        assert decoded is not None
        assert float(decoded.mean()) > 40.0

        streamed_video = client.get(f"{URL}/catalog/{clip['id']}/video")
        assert streamed_video.status_code == 200
        assert streamed_video.headers["content-type"] == "video/mp4"

        queue_cfg = {
            "sourceId": clip["id"],
            "name": "Uploaded portrait line",
            "timezone": "UTC",
            "detector": "motion",
            "tracker": "sort",
            "roiPolygon": [{"x": 0.1, "y": 0.4}, {"x": 0.9, "y": 0.4}, {"x": 0.9, "y": 0.8}, {"x": 0.1, "y": 0.8}],
            "exitLine": {"a": {"x": 0.1, "y": 0.78}, "b": {"x": 0.9, "y": 0.78}, "serviceSide": "left"},
        }
        queue_res = client.post(f"{URL}/queues", json=queue_cfg)
        assert queue_res.status_code == 201
        run_id = client.post(
            f"{URL}/queue-runs", json={"queueId": queue_res.json()["id"], "clipId": clip["id"], "speed": 32}
        ).json()["id"]

        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            summary = client.get(f"{URL}/queue-runs/{run_id}/summary").json()
            if summary["status"] != "RUNNING":
                break
            time.sleep(0.05)
        assert summary["status"] == "COMPLETED"

        overlay = client.get(f"{URL}/queue-runs/{run_id}/overlay")
        assert overlay.status_code == 200
        assert overlay.json()["width"] == 180
        assert overlay.json()["height"] == 320
        assert len(overlay.json()["frames"]) > 0
        # Ephemeral overlay data is never in aggregate events or CSV export.
        assert "trackId" not in str(client.get(f"{URL}/queue-runs/{run_id}/events").json())
        assert "trackId" not in client.get(f"{URL}/queue-runs/{run_id}/export.csv").text

        assert client.delete(f"{URL}/queue-runs/{run_id}").status_code == 204
        assert client.get(f"{URL}/queue-runs/{run_id}/overlay").status_code == 404
        assert client.delete(f"{URL}/uploads/{clip['id']}").status_code == 204
        assert client.delete(f"{URL}/uploads/{clip['id']}").status_code == 404

    assert not any((tmp_path / "data" / "uploads").iterdir())


def test_upload_size_limit_and_store_ttl(tmp_path: Path) -> None:
    sample_mp4 = tmp_path / "small.mp4"
    _make_portrait_mp4(sample_mp4, dark_prefix=4, usable_frames=0)
    settings = Settings.from_env(
        {"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "data"), "QUEUE_ANALYTICS_MAX_VIDEO_BYTES": "256"}, root=ROOT
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as client:
        too_big = client.post(f"{URL}/uploads", content=b"0" * 512, headers={"Content-Type": "video/mp4"})
        assert too_big.status_code == 413

    limits = VideoLimits(max_bytes=5_000_000, max_width=1920, max_height=1080, max_frames=500, max_duration_s=60)
    assert first_usable_frame(sample_mp4, limits, max_scan=2).index == 0

    missing = tmp_path / "empty.mp4"
    missing.write_bytes(b"xx")
    with pytest.raises(DecodeError):
        first_usable_frame(missing, limits)

    async def _chunked(parts: list[bytes]) -> AsyncIterator[bytes]:
        for part in parts:
            yield part

    with pytest.raises(DecodeError):
        asyncio.run(stream_to_file(_chunked([b"", b"short"]), tmp_path / "short.bin", max_bytes=100))
    with pytest.raises(UploadTooLargeError):
        asyncio.run(stream_to_file(_chunked([b"0" * 10, b"0" * 10]), tmp_path / "big.bin", max_bytes=15))

    store = UploadStore(tmp_path / "ttl", max_uploads=1, ttl_seconds=0.05)
    store.clear()  # no-op when folder does not exist yet
    bad_stage = tmp_path / "bad.mp4"
    bad_stage.write_bytes(b"not_mp4")
    with pytest.raises(DecodeError):
        store.register(bad_stage, ".mp4", "0" * 64, limits, owner="")

    clip_a = tmp_path / "a.mp4"
    _make_portrait_mp4(clip_a)
    clip_b = tmp_path / "b.mp4"
    _make_portrait_mp4(clip_b)
    first = store.register(clip_a, ".mp4", hashlib.sha256(clip_a.read_bytes()).hexdigest(), limits, owner="")
    second = store.register(clip_b, ".mp4", hashlib.sha256(clip_b.read_bytes()).hexdigest(), limits, owner="")
    assert store.get(second.sample_id, owner="").sample_id == second.sample_id
    assert not first.video_path.exists()
    time.sleep(0.08)
    with pytest.raises(CatalogError):
        store.get(second.sample_id, owner="")
    store.clear()


def test_overlay_expires_after_ttl_and_records_finish_events(tmp_path: Path) -> None:
    settings = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "data")}, root=ROOT)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as client:
        q = client.post(
            f"{URL}/queues",
            json={
                "sourceId": "orderly",
                "name": "TTL overlay",
                "timezone": "UTC",
                "detector": "frozen",
                "roiPolygon": [
                    {"x": 0.24, "y": 0.53},
                    {"x": 0.80, "y": 0.53},
                    {"x": 0.80, "y": 0.92},
                    {"x": 0.24, "y": 0.92},
                ],
                "exitLine": {"a": {"x": 0.80, "y": 0.52}, "b": {"x": 0.80, "y": 0.93}, "serviceSide": "left"},
            },
        ).json()
        started = client.post(f"{URL}/queue-runs", json={"queueId": q["id"], "clipId": "orderly", "speed": 32})
        run_id = started.json()["id"]
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if client.get(f"{URL}/queue-runs/{run_id}/summary").json()["status"] != "RUNNING":
                break
            time.sleep(0.05)
        overlay = client.get(f"{URL}/queue-runs/{run_id}/overlay").json()
        assert len(overlay["events"]) >= 2

    db = Database(tmp_path / "r.db")
    db.migrate()
    runners = Runners(Repository(db), Catalog.load(ROOT / "samples"), settings)
    runners._overlay_ttl = 0.01
    cfg = QueueConfig(
        sourceId="orderly",
        name="n",
        roiPolygon=[Coordinate(x=0.1, y=0.1), Coordinate(x=0.9, y=0.1), Coordinate(x=0.9, y=0.9)],
        exitLine=ExitLine(a=Coordinate(x=0.1, y=0.5), b=Coordinate(x=0.9, y=0.5), serviceSide="left"),
    )
    clip = runners.resolve_clip("orderly", owner="")
    for idx in range(18):
        runners._init_overlay(f"r{idx}", cfg, clip)
    assert runners.overlay("r0") is None
    assert runners.overlay("r17") is not None
    runners._finish_overlay_events("r17", (Transition(1, Outcome.LOST, 0, 1.0, 0.9),))
    runners._finish_overlay_events("r17", ())
    runners._finish_overlay_events("nonexistent", (Transition(1, Outcome.LOST, 0, 1.0, 0.9),))
    leftover = tmp_path / "data" / "uploads" / "leftover.mp4"
    leftover.parent.mkdir(parents=True, exist_ok=True)
    leftover.write_bytes(b"temp")
    time.sleep(0.03)
    assert runners.overlay("r17") is None
    runners.shutdown()
    assert not leftover.exists()
