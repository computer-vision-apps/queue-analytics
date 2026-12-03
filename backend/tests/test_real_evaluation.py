"""Unit and API tests for M6 real-world test evaluation and anonymized failure gallery."""

import json
import zipfile
from pathlib import Path
from typing import Any, cast

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_http_workflow import ROOT, URL

from queue_analytics.api.app import create_app
from queue_analytics.domain.engine import Outcome, Transition
from queue_analytics.evaluation.failure_gallery import (
    FailureCase,
    anonymize_frame_heads,
    generate_failure_gallery,
    pixelate_region,
)
from queue_analytics.evaluation.real_benchmark import (
    _aggregate_combo,
    _match_events,
    _to_markdown,
    _wait_errors,
    run_benchmark,
)
from queue_analytics.settings import Settings
from queue_analytics.vision.types import Box, Image

pytest_plugins = ("test_http_workflow",)


def _write_test_clip(path: Path, *, frames: int = 16) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), 8.0, (160, 120))
    for i in range(frames):
        image = np.full((120, 160, 3), 24, dtype=np.uint8)
        x = 25 + i * 5
        cv2.rectangle(image, (x, 30), (x + 20, 90), (235, 235, 235), -1)
        writer.write(image)
    writer.release()


def test_real_benchmark_event_wait_and_markdown_aggregation() -> None:
    predicted = [
        Transition(track=1, outcome=Outcome.ENTERED_QUEUE, version=1, seconds=4.0, confidence=0.9, dwell=None),
        Transition(track=1, outcome=Outcome.REACHED_SERVICE, version=2, seconds=10.5, confidence=0.9, dwell=6.5),
        Transition(track=2, outcome=Outcome.LEFT_UNSERVED, version=1, seconds=25.0, confidence=0.8, dwell=2.0),
        Transition(track=3, outcome=Outcome.LOST, version=1, seconds=26.0, confidence=0.5, dwell=None),
    ]
    truth = [
        {"seconds": 4.2, "outcome": "ENTERED_QUEUE", "dwell": None},
        {"seconds": 10.0, "outcome": "REACHED_SERVICE", "dwell": 8.0},
        {"seconds": 19.0, "outcome": "ENTERED_QUEUE", "dwell": None},
        {"seconds": 21.0, "outcome": "IGNORED_OUTCOME", "dwell": None},
    ]
    matched = _match_events(predicted, truth)
    assert matched["events"]["ENTERED_QUEUE"]["tp"] == 1
    assert matched["events"]["ENTERED_QUEUE"]["fn"] == 1
    assert matched["events"]["REACHED_SERVICE"]["precision"] == pytest.approx(1.0)
    assert matched["events"]["LEFT_UNSERVED"]["fp"] == 1
    assert matched["dwellMaeSeconds"] == pytest.approx(1.5)

    wait_mae, wait_bias, wait_samples = _wait_errors(truth, second_lengths={10: 3}, join_times=[1.0, 4.0, 8.0])
    assert wait_samples == 1
    assert wait_mae is not None
    assert wait_bias is not None
    assert _wait_errors(truth, second_lengths={}, join_times=[]) == (None, None, 0)

    clip_row: dict[str, Any] = {
        "scene": "clip_a",
        "split": "test",
        "detector": "yolox",
        "tracker": "bytetrack",
        "experiment": "yolox + bytetrack",
        "usableSamples": 10,
        "sampledSeconds": 10,
        "events": matched["events"],
        "lengthMae": 1.25,
        "dwellMaeSeconds": 1.5,
        "waitMaeSeconds": 2.0,
        "waitBiasSeconds": -2.0,
        "idf1": 0.75,
        "p50Ms": 45.0,
        "p95Ms": 60.0,
    }
    matrix_row = _aggregate_combo([clip_row], "yolox", "bytetrack")
    assert matrix_row["lengthMae"] == pytest.approx(1.25)
    assert matrix_row["idf1"] == pytest.approx(0.75)
    env = {"cpu": "TestCPU", "logicalCores": 8, "python": "3.13", "opencv": "4.14", "date": "2026-11-30"}
    md = _to_markdown({"environment": env, "matrix": [matrix_row], "clips": [clip_row]})
    assert "## Detector by Tracker Summary" in md
    assert "yolox + bytetrack" in md


def test_real_benchmark_and_failure_gallery_end_to_end_on_synthetic_fixture(tmp_path: Path) -> None:
    _write_test_clip(tmp_path / "data" / "mot17" / "MOT17-99-FRCNN-raw.mp4", frames=24)
    _write_test_clip(tmp_path / "data" / "wikimedia" / "short_wm.mp4", frames=16)
    labels_zip = tmp_path / "data" / "mot17" / "MOT17Labels.zip"
    with zipfile.ZipFile(labels_zip, "w") as archive:
        archive.writestr("train/MOT17-99-FRCNN/seqinfo.ini", "[Sequence]\nimWidth=160\nimHeight=120\n")
        archive.writestr("train/MOT17-99-FRCNN/gt/gt.txt", "1,1,25,30,20,60,1,1,1\n2,1,30,30,20,60,1,1,1\n")

    truth_path = tmp_path / "truth.json"
    truth_payload = {
        "clips": [
            {
                "id": "MOT17-99-FRCNN",
                "source": "mot17",
                "file": "MOT17-99-FRCNN-raw.mp4",
                "split": "test",
                "startSeconds": 0.0,
                "endSeconds": 1.2,
                "polygon": [[0.1, 0.2], [0.9, 0.2], [0.9, 0.9], [0.1, 0.9]],
                "exitLine": {"a": [0.7, 0.2], "b": [0.7, 0.9], "serviceSide": "right"},
                "lengthsBySecond": {"0": 1, "1": 1},
                "events": [{"seconds": 1.0, "outcome": "ENTERED_QUEUE", "dwell": None}],
            },
            {
                "id": "short_wm",
                "source": "wikimedia",
                "file": "short_wm.mp4",
                "split": "test",
                "startSeconds": 0.0,
                "endSeconds": 0.6,
                "polygon": [[0.1, 0.2], [0.9, 0.2], [0.9, 0.9], [0.1, 0.9]],
                "exitLine": {"a": [0.7, 0.2], "b": [0.7, 0.9], "serviceSide": "right"},
                "lengthsBySecond": {"0": 1},
                "events": [],
            },
        ]
    }
    truth_path.write_text(json.dumps(truth_payload), encoding="utf-8")

    out_dir = tmp_path / "out"
    payload = run_benchmark(truth_path, out_dir, split="test", stride=2, detectors=("motion",), root=tmp_path)
    assert len(payload["matrix"]) == 3
    assert (out_dir / "real-results.md").is_file()

    gallery_dir = tmp_path / "gallery"
    rendered_case = FailureCase(
        filename="synthetic_case.jpg",
        clip_id="short_wm",
        detector="motion",
        tracker="bytetrack",
        target_seconds=0.8,
        title="Synthetic failure check",
        reason="Checks end-to-end head anonymization and motion box drawing.",
        metric_note="Fixture check",
        extra_bands=((0.0, 0.0, 0.2, 0.2),),
    )
    missing_case = FailureCase(
        filename="out_of_range.jpg",
        clip_id="short_wm",
        detector="motion",
        tracker="bytetrack",
        target_seconds=99.0,
        title="Target past clip end",
        reason="Verifies graceful None when frame lies past end.",
        metric_note="None",
    )
    items = generate_failure_gallery(
        gallery_dir,
        out_dir / "real-results.json",
        truth_path,
        root=tmp_path,
        cases=(rendered_case, missing_case),
        person_detector="motion",
    )
    assert len(items) == 1
    assert (gallery_dir / "synthetic_case.jpg").is_file()
    updated = json.loads((out_dir / "real-results.json").read_text(encoding="utf-8"))
    assert len(updated["failureGallery"]) == 1

    no_json = generate_failure_gallery(
        gallery_dir,
        out_dir / "absent.json",
        truth_path,
        root=tmp_path,
        cases=(missing_case,),
        person_detector="motion",
    )
    assert no_json == []


def test_pixelate_and_anonymize_modify_head_band_in_place() -> None:
    rng = np.random.default_rng(7)
    frame = cast(Image, rng.integers(0, 255, size=(120, 160, 3), dtype=np.uint8))
    original = frame.copy()
    pixelate_region(frame, (0, 0, 1, 1))
    assert np.array_equal(frame, original)
    anonymize_frame_heads(frame, [Box(20.0, 20.0, 70.0, 100.0)], extra_bands=((0.0, 0.0, 0.25, 0.25),))
    assert not np.array_equal(frame[:40, :80], original[:40, :80])


def test_failure_gallery_refuses_mot17_pixel_redistribution(tmp_path: Path) -> None:
    truth_path = tmp_path / "truth.json"
    truth_path.write_text(
        json.dumps(
            {
                "clips": [
                    {
                        "id": "MOT17-04-FRCNN",
                        "source": "mot17",
                        "file": "MOT17-04-FRCNN-raw.mp4",
                        "split": "test",
                        "polygon": [[0.1, 0.2], [0.9, 0.2], [0.9, 0.9], [0.1, 0.9]],
                        "exitLine": {"a": [0.7, 0.2], "b": [0.7, 0.9], "serviceSide": "right"},
                        "lengthsBySecond": {"0": 1},
                        "events": [],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    mot_case = FailureCase(
        filename="blocked_mot.jpg",
        clip_id="MOT17-04-FRCNN",
        detector="motion",
        tracker="bytetrack",
        target_seconds=1.0,
        title="Should refuse MOT17 frame export",
        reason="MOT17 cannot be redistributed.",
        metric_note="Refused",
    )
    with pytest.raises(ValueError, match="MOT17"):
        generate_failure_gallery(
            tmp_path / "gallery",
            tmp_path / "results.json",
            truth_path,
            root=tmp_path,
            cases=(mot_case,),
            person_detector="motion",
        )


def test_default_failure_cases_and_tracked_gallery_omit_mot17() -> None:
    from queue_analytics.evaluation.failure_gallery import CASES

    assert all(case.clip_id != "MOT17-04-FRCNN" or case.diagram for case in CASES)
    failures_dir = ROOT / "docs" / "screenshots" / "failures"
    assert not (failures_dir / "yolox_plaza_scale_miss.jpg").exists()


def test_demo_gif_scene_cut_guard_and_closeup_anonymization() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("generate_demo_gif", ROOT / "tools" / "generate_demo_gif.py")
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    steady_a = np.full((90, 160, 3), 40, dtype=np.uint8)
    steady_b = np.full((90, 160, 3), 48, dtype=np.uint8)
    cut_frame = np.full((90, 160, 3), 210, dtype=np.uint8)
    assert mod.is_scene_cut(None, steady_a) is False
    assert mod.is_scene_cut(steady_a, steady_b) is False
    assert mod.is_scene_cut(steady_a, cut_frame) is True

    rng = np.random.default_rng(11)
    closeup = cast(Image, rng.integers(0, 255, size=(120, 160, 3), dtype=np.uint8))
    before = closeup.copy()
    anonymize_frame_heads(closeup, [Box(50.0, 5.0, 130.0, 118.0)])
    assert not np.array_equal(closeup[:60, 40:145], before[:60, 40:145])


def test_real_evaluation_and_failure_image_routes(tmp_path: Path) -> None:
    results = tmp_path / "results.json"
    results.write_text(
        json.dumps({"environment": {"cpu": "CPU", "logicalCores": 4, "opencv": "4.14"}, "scenes": []}),
        encoding="utf-8",
    )
    real_payload = {
        "environment": {"cpu": "CPU", "logicalCores": 4, "opencv": "4.14"},
        "split": "test",
        "matrix": [],
        "failureGallery": [],
    }
    (tmp_path / "real-results.json").write_text(json.dumps(real_payload), encoding="utf-8")
    failures_dir = tmp_path / "failures"
    failures_dir.mkdir()
    (failures_dir / "sample_fail.jpg").write_bytes(b"\xff\xd8\xff\xd9")

    settings = Settings.from_env(
        {
            "QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "db"),
            "QUEUE_ANALYTICS_RESULTS_PATH": str(results),
            "QUEUE_ANALYTICS_FAILURES_DIR": str(failures_dir),
        },
        root=ROOT,
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as client:
        data = client.get(f"{URL}/evaluation/results").json()
        assert data["realEvaluation"]["split"] == "test"

        ok = client.get(f"{URL}/evaluation/failures/sample_fail.jpg")
        assert ok.status_code == 200
        assert ok.headers["content-type"] == "image/jpeg"
        assert ok.headers["cache-control"] == "no-store"

        assert client.get(f"{URL}/evaluation/failures/missing.jpg").status_code == 404
        assert client.get(f"{URL}/evaluation/failures/bad-name.png").status_code == 422
