"""Offline unit checks for MOT17 truth parsing, IoU distance matrix, and single-pass evaluation."""

from __future__ import annotations

import zipfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from queue_analytics.evaluation.mot_eval import (
    MotEvalOptions,
    evaluate_mot17_trackers,
    iou_distance_matrix,
    load_mot17_truth,
)
from queue_analytics.settings import Settings
from queue_analytics.vision.types import Box


def _write_clip(path: Path, *, frames: int = 8) -> None:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), 10.0, (160, 120))
    for i in range(frames):
        image = np.full((120, 160, 3), 20, dtype=np.uint8)
        x = 20 + i * 10
        cv2.rectangle(image, (x, 20), (x + 24, 80), (240, 240, 240), -1)
        writer.write(image)
    writer.release()


def test_mot17_truth_loader_distance_matrix_and_eval(tmp_path: Path) -> None:
    labels_zip = tmp_path / "MOT17Labels.zip"
    with zipfile.ZipFile(labels_zip, "w") as archive:
        archive.writestr("train/MOT17-99-FRCNN/seqinfo.ini", "[Sequence]\nimWidth=320\nimHeight=240\n")
        archive.writestr(
            "train/MOT17-99-FRCNN/gt/gt.txt",
            "\n".join(
                [
                    "1,1,40,40,48,120,1,1,1",
                    "2,1,60,40,48,120,1,1,1",
                    "3,1,80,40,48,120,1,1,1",
                    "badrow",
                    "4,2,10,10,20,20,0,7,1",  # ignored non-pedestrian / mark=0
                ]
            ),
        )
    truth = load_mot17_truth(labels_zip, "MOT17-99-FRCNN")
    assert truth.width == 320
    assert set(truth.boxes_by_frame) == {0, 1, 2}

    dist = iou_distance_matrix([Box(0, 0, 10, 10)], [Box(0, 0, 10, 10), Box(100, 100, 110, 110)])
    assert dist[0, 0] == pytest.approx(0.0)
    assert np.isnan(dist[0, 1])
    assert iou_distance_matrix([], [Box(0, 0, 1, 1)]).shape == (0, 1)

    video = tmp_path / "MOT17-99-FRCNN-raw.mp4"
    _write_clip(video, frames=14)
    settings = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path)})
    results = evaluate_mot17_trackers(
        video,
        truth,
        settings,
        MotEvalOptions(detector_name="motion", trackers=("greedy", "sort", "bytetrack"), stride=1),
    )
    assert len(results) == 3
    assert {r["tracker"] for r in results} == {"greedy", "sort", "bytetrack"}
    assert all(r["frames"] == 14 for r in results)
