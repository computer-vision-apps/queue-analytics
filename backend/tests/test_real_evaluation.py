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
from queue_analytics.domain.summary import WaitHistory
from queue_analytics.evaluation.failure_gallery import (
    CASES,
    FailureCase,
    anonymize_frame_heads,
    catalog_entries,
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


_ARRIVAL = [{"seconds": 20.2, "entrySeconds": 10.2, "outcome": "REACHED_SERVICE", "dwell": 10.0}]
_JOINS = [5.0, 8.0, 9.5]  # all before the 10.2 s entry, so the arrival rate is known at that moment
_FLOW = WaitHistory(_JOINS, [7.0, 9.0])


def test_entry_forecast_never_uses_a_headcount_observed_after_entry() -> None:
    """[QUEUE-P1-1] The only headcount arrives at 10.8 s, after the 10.2 s entry: no forecast, still eligible."""
    from queue_analytics.evaluation.real_benchmark import _entry_wait_errors

    result = _entry_wait_errors(_ARRIVAL, [(10.8, 3)], _FLOW)
    assert result["eligible"] == 1
    assert result["samples"] == 0
    assert result["availability"] == pytest.approx(0.0)
    assert result["maeSeconds"] is None
    assert result["absErrors"] == []
    assert result["excluded"] == {"stale": 1}


def test_entry_forecast_uses_the_earlier_of_an_earlier_and_a_later_headcount() -> None:
    from queue_analytics.evaluation.real_benchmark import _entry_wait_errors

    earlier = _entry_wait_errors(_ARRIVAL, [(10.0, 2)], _FLOW)
    both = _entry_wait_errors(
        _ARRIVAL, [(10.0, 2), (10.8, 9)], WaitHistory([*_JOINS, 10.3, 10.4, 10.5], [7.0, 9.0, 10.6]),
    )
    assert both["samples"] == 1
    assert both["signedErrors"] == earlier["signedErrors"]  # the 10.8 s reading of 9 people changed nothing


def test_entry_forecast_accepts_a_headcount_observed_exactly_at_entry() -> None:
    from queue_analytics.evaluation.real_benchmark import _entry_wait_errors

    result = _entry_wait_errors(_ARRIVAL, [(10.2, 2)], _FLOW)
    assert result["eligible"] == result["samples"] == 1
    assert result["availability"] == pytest.approx(1.0)


def test_entry_forecast_ignores_a_headcount_that_is_too_old() -> None:
    from queue_analytics.evaluation.real_benchmark import _entry_wait_errors

    result = _entry_wait_errors(_ARRIVAL, [(8.0, 2)], _FLOW)
    assert (result["eligible"], result["samples"]) == (1, 0)


def test_the_retrospective_exit_measure_still_uses_the_exit_second() -> None:
    """Retrospective by definition: evaluated when the entrant reaches the till, from that second's headcount."""
    mae, bias, samples = _wait_errors(_ARRIVAL, second_lengths={20: 3}, join_times=[10.5, 15.0, 19.0])
    assert samples == 1
    assert mae is not None
    assert bias is not None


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

    from queue_analytics.evaluation.real_benchmark import _entry_wait_errors

    entry_res = _entry_wait_errors(truth, [(2.0, 1), (10.0, 5)], WaitHistory([1.0, 4.0, 8.0]))
    assert entry_res["eligible"] == 1
    assert entry_res["samples"] == 0
    assert entry_res["availability"] == 0
    assert entry_res["biasSeconds"] is None
    assert entry_res["maeSeconds"] is None
    assert entry_res["excluded"] == {"low_arrival_rate": 1}
    assert matched["timestampMaeSeconds"] == pytest.approx(0.35)
    assert matched["dwellMatched"] == 1

    clip_a: dict[str, Any] = {
        "scene": "clip_a",
        "split": "test",
        "source": "real_clips",
        "detector": "yolox",
        "tracker": "bytetrack",
        "experiment": "yolox + bytetrack",
        "usableSamples": 10,
        "sampledSeconds": 10,
        "frameSteps": 20,
        "stepMs": [10.0] * 19 + [100.0],
        "lengthErrors": [1.0] * 10,
        "dwellErrors": [1.5],
        "dwellSignedErrors": [-1.5],
        "truthDwellSamples": 1,
        "timestampAbsErrors": [0.2, 0.5],
        "timestampSignedErrors": [-0.2, 0.5],
        "tillTimestampAbsErrors": [0.5],
        "entryWaitAbsErrors": [6.0],
        "entryWaitSignedErrors": [-6.0],
        "entryWaitEligible": 1,
        "retroWaitAbsErrors": [8.7],
        "retroWaitSignedErrors": [8.7],
        "retroWaitEligible": 1,
        "eventsScored": True,
        "tillScored": True,
        "events": matched["events"],
        "lengthMae": 1.0,
        "dwellMaeSeconds": 1.5,
        "waitMaeSeconds": 8.7,
        "waitBiasSeconds": 8.7,
        "entryWaitMaeSeconds": 6.0,
        "entryWaitBiasSeconds": -6.0,
        "entryWaitSamples": 1,
        "entryWaitAvailability": 1.0,
        "retrospectiveWaitMaeSeconds": 8.7,
        "retrospectiveWaitBiasSeconds": 8.7,
        "retrospectiveWaitSamples": 1,
        "predArrivalRatePerMin": 3.0,
        "truthArrivalRatePerMin": 6.0,
        "arrivalRateErrorPerMin": -3.0,
        "timestampMaeSeconds": 0.35,
        "timestampBiasSeconds": 0.15,
        "idf1": 0.75,
        "gtDetections": 40,
        "p50Ms": 10.0,
        "p95Ms": 14.5,
    }
    clip_b: dict[str, Any] = {
        **clip_a,
        "scene": "clip_b",
        "usableSamples": 2,
        "sampledSeconds": 2,
        "frameSteps": 2,
        "stepMs": [90.0, 90.0],
        "lengthErrors": [4.0, 4.0],
        "dwellErrors": [],
        "dwellSignedErrors": [],
        "truthDwellSamples": 0,
        "timestampAbsErrors": [],
        "timestampSignedErrors": [],
        "tillTimestampAbsErrors": [],
        "entryWaitAbsErrors": [],
        "entryWaitSignedErrors": [],
        "entryWaitEligible": 0,
        "retroWaitAbsErrors": [],
        "retroWaitSignedErrors": [],
        "retroWaitEligible": 0,
        "idf1": None,
        "gtDetections": 0,
        "p50Ms": 90.0,
        "p95Ms": 90.0,
    }
    matrix_row = _aggregate_combo([clip_a, clip_b], "yolox", "bytetrack")
    # Pooled across 22 frames ([10]*19 + [90, 90, 100]), NOT unweighted clip mean (10+90)/2 = 50.
    assert matrix_row["p50Ms"] == pytest.approx(10.0)
    assert matrix_row["p95Ms"] == pytest.approx(90.0)
    # Pooled length MAE across 12 usable seconds ((10*1 + 2*4)/12 = 1.5), NOT unweighted (1+4)/2 = 2.5.
    assert matrix_row["lengthMae"] == pytest.approx(1.5)
    assert matrix_row["entryWaitMaeSeconds"] == pytest.approx(6.0)
    assert matrix_row["retrospectiveWaitMaeSeconds"] == pytest.approx(8.7)
    assert matrix_row["idf1"] == pytest.approx(0.75)
    env = {"cpu": "TestCPU", "logicalCores": 8, "python": "3.13", "opencv": "4.14", "date": "2026-11-30"}
    md = _to_markdown({"environment": env, "matrix": [matrix_row], "clips": [clip_a]})
    assert "## Detector by Tracker Summary" in md
    assert "yolox + bytetrack" in md


def _synthetic_truth(tmp_path: Path) -> Path:
    """Write two tiny clips, MOT labels and a truth file under ``tmp_path``; return the truth path."""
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
    return truth_path


def test_real_benchmark_and_failure_gallery_end_to_end_on_synthetic_fixture(tmp_path: Path) -> None:
    truth_path = _synthetic_truth(tmp_path)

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


def _touch_gallery_images(failures_dir: Path, names: list[str]) -> None:
    failures_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        (failures_dir / name).write_bytes(b"\xff\xd8\xff\xd9")


def test_catalog_entries_list_only_approved_cases_whose_image_exists(tmp_path: Path) -> None:
    _touch_gallery_images(tmp_path, [CASES[0].filename, CASES[3].filename, "unrelated.jpg"])
    entries = catalog_entries(tmp_path)
    assert [e["image"] for e in entries] == [CASES[0].filename, CASES[3].filename]
    assert entries[0] == {
        "image": CASES[0].filename,
        "clipId": CASES[0].clip_id,
        "detector": CASES[0].detector,
        "tracker": CASES[0].tracker,
        "title": CASES[0].title,
        "reason": CASES[0].reason,
        "metricNote": CASES[0].metric_note,
    }
    assert catalog_entries(tmp_path / "absent") == []


def test_rebuilding_results_keeps_the_approved_failure_gallery(tmp_path: Path) -> None:
    truth_path = _synthetic_truth(tmp_path)
    _touch_gallery_images(tmp_path / "docs" / "screenshots" / "failures", [c.filename for c in CASES])
    payload = run_benchmark(truth_path, tmp_path / "out", split="test", stride=2, detectors=("motion",), root=tmp_path)
    assert [e["image"] for e in payload["failureGallery"]] == [c.filename for c in CASES]
    saved = json.loads((tmp_path / "out" / "real-results.json").read_text(encoding="utf-8"))
    assert saved["failureGallery"] == payload["failureGallery"]
    assert "scale_and_surge_diagram.jpg" in (tmp_path / "out" / "real-results.md").read_text(encoding="utf-8")


def test_published_results_list_all_four_failure_examples_and_their_images_load(tmp_path: Path) -> None:
    settings = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "db")}, root=ROOT)
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as client:
        gallery = client.get(f"{URL}/evaluation/results").json()["realEvaluation"]["failureGallery"]
        assert [item["image"] for item in gallery] == [case.filename for case in CASES]
        assert len(gallery) == 4
        for item in gallery:
            image = client.get(f"{URL}/evaluation/failures/{item['image']}")
            assert image.status_code == 200
            assert image.headers["content-type"] == "image/jpeg"
            decoded = cv2.imdecode(np.frombuffer(image.content, dtype=np.uint8), cv2.IMREAD_COLOR)
            assert decoded is not None
            assert min(decoded.shape[:2]) > 100


def test_readme_results_table_quotes_the_saved_artifact_run() -> None:
    artifact = json.loads((ROOT / "evaluation" / "results" / "real-results.json").read_text(encoding="utf-8"))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"Measured on **{artifact['environment']['date'][:10]} UTC**" in readme
    names = {"motion": "Motion", "reference": "Reference", "yolox": "YOLOX", "greedy": "Greedy", "sort": "SORT",
             "bytetrack": "ByteTrack"}  # fmt: skip
    by_label = {f"{names[r['detector']]} + {names[r['tracker']]}": r for r in artifact["matrix"]}
    quoted = [ln.replace("*", "") for ln in readme.splitlines() if ln.startswith("| ")]
    quoted = [ln for ln in quoted if ln.split("|")[1].strip() in by_label]
    assert len(quoted) >= 6
    for line in quoted:
        row = by_label[line.split("|")[1].strip()]
        assert line.rstrip(" |").endswith(f"{row['p50Ms']:.1f} / {row['p95Ms']:.1f}"), line
        assert f"{row['usableSeconds']}/{row['totalSeconds']}" in line, line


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


def test_blind_export_cli_and_route_omit_predictions_and_draft_truth(tmp_path: Path) -> None:
    from queue_analytics.evaluation.blind_export import build_blind_template
    from queue_analytics.evaluation.blind_export import main as blind_main

    truth_path = ROOT / "evaluation" / "real_truth.json"
    truth = json.loads(truth_path.read_text(encoding="utf-8"))
    template = build_blind_template(truth, split="test")
    assert template["humanReviewStatus"] == "pending"
    assert len(template["clips"]) == 5
    for clip in template["clips"]:
        assert clip["events"] == []
        assert clip["eventsAnnotated"] is None
        assert clip["dwellAnnotated"] is None
        assert clip["lengthsBySecond"]
        assert all(v is None for v in clip["lengthsBySecond"].values())

    out_file = tmp_path / "blind.json"
    assert blind_main(["--truth", str(truth_path), "--split", "test", "--out", str(out_file)]) == 0
    assert json.loads(out_file.read_text(encoding="utf-8")) == template

    results = tmp_path / "results.json"
    results.write_text(
        json.dumps({"environment": {"cpu": "CPU", "logicalCores": 4, "opencv": "4.14"}, "scenes": []}),
        encoding="utf-8",
    )
    settings = Settings.from_env(
        {
            "QUEUE_ANALYTICS_DATA_DIR": str(tmp_path / "db"),
            "QUEUE_ANALYTICS_RESULTS_PATH": str(results),
            "QUEUE_ANALYTICS_REAL_TRUTH_PATH": str(truth_path),
        },
        root=ROOT,
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8020") as client:
        resp = client.get(f"{URL}/evaluation/blind-export?split=test")
        assert resp.status_code == 200
        assert "blind-annotation-template.json" in resp.headers["content-disposition"]
        assert resp.json()["clips"][0]["events"] == []
        assert all(v is None for v in resp.json()["clips"][0]["lengthsBySecond"].values())

        queue = client.post(
            f"{URL}/queues",
            json={
                "sourceId": "orderly",
                "name": "Blind QA",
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
        run_resp = client.post(
            f"{URL}/queue-runs",
            json={"queueId": queue["id"], "clipId": "orderly", "speed": 32},
        ).json()
        run_id = run_resp["id"]
        run_blind = client.get(f"{URL}/evaluation/blind-export?run_id={run_id}")
        assert run_blind.status_code == 200
        assert run_blind.json()["clips"][0]["id"] == "orderly"
        assert run_blind.json()["clips"][0]["events"] == []
        assert all(v is None for v in run_blind.json()["clips"][0]["lengthsBySecond"].values())


def test_absent_event_labels_are_unscored_and_provenance_groups_separate(tmp_path: Path) -> None:
    _write_test_clip(tmp_path / "data" / "wikimedia" / "unannotated.mp4", frames=16)
    truth_path = tmp_path / "truth.json"
    truth_path.write_text(
        json.dumps(
            {
                "clips": [
                    {
                        "id": "unannotated",
                        "source": "wikimedia",
                        "file": "unannotated.mp4",
                        "split": "test",
                        "startSeconds": 0.0,
                        "endSeconds": 1.0,
                        "polygon": [[0.1, 0.2], [0.9, 0.2], [0.9, 0.9], [0.1, 0.9]],
                        "exitLine": {"a": [0.7, 0.2], "b": [0.7, 0.9], "serviceSide": "right"},
                        "lengthsBySecond": {"0": 1},
                        "events": [],
                        "labelProvenance": {
                            "trajectories": "absent",
                            "queueLengths": "author_visual_draft",
                            "events": "absent",
                            "eventsAnnotated": False,
                            "tillAnnotated": False,
                            "dwellAnnotated": False,
                            "humanQueueReview": "pending",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    payload = run_benchmark(truth_path, tmp_path / "out", split="test", stride=1, detectors=("motion",), root=tmp_path)
    assert payload["provenance"]["humanQueueReview"] == "pending"
    assert payload["clips"][0]["eventsScored"] is False
    assert payload["clips"][0]["events"]["LEFT_UNSERVED"]["scored"] is False
    assert payload["clips"][0]["events"]["LEFT_UNSERVED"]["fp"] == 0
    assert payload["matrix"][0]["leavePrecision"] is None
    assert payload["provenanceBreakdown"][0]["group"] == "wikimedia_draft"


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
