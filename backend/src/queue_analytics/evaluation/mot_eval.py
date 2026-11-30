"""MOT17 multi-object tracking evaluation (MOTA, IDF1, ID switches) via py-motmetrics."""

from __future__ import annotations

import argparse
import configparser
import csv
import json
import sys
import zipfile
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import motmetrics as mm  # type: ignore[import-untyped]
import numpy as np
from numpy.typing import NDArray

from queue_analytics.settings import Settings
from queue_analytics.vision.decode import iter_frames
from queue_analytics.vision.pipeline import detection_confidence, detector_for, tracker_for
from queue_analytics.vision.types import Box, Detection, Track

_MOT_MAX_IOU_DIST = 0.5
_PEDESTRIAN_CLASS = 1
_GT_MIN_COLUMNS = 8


@dataclass(frozen=True, slots=True)
class MotEvalOptions:
    detector_name: str = "yolox"
    trackers: Sequence[str] = ("greedy", "sort", "bytetrack")
    confidence: float = 0.30
    nms_iou: float = 0.45
    stride: int = 2


@dataclass(frozen=True, slots=True)
class MotSequenceTruth:
    width: int
    height: int
    boxes_by_frame: dict[int, list[tuple[int, Box]]]


def load_mot17_truth(labels_zip: Path, sequence: str) -> MotSequenceTruth:
    """Load scaled ground-truth pedestrian tracks from MOT17Labels.zip."""
    with zipfile.ZipFile(labels_zip) as archive:
        ini_text = archive.read(f"train/{sequence}/seqinfo.ini").decode("utf-8")
        cfg = configparser.ConfigParser()
        cfg.read_string(ini_text)
        seq = cfg["Sequence"]
        width = int(seq["imWidth"])
        height = int(seq["imHeight"])
        gt_lines = archive.read(f"train/{sequence}/gt/gt.txt").decode("utf-8").splitlines()

    by_frame: dict[int, list[tuple[int, Box]]] = defaultdict(list)
    for row in csv.reader(gt_lines):
        if len(row) < _GT_MIN_COLUMNS:
            continue
        frame_1based = int(row[0])
        track_id = int(row[1])
        x, y, w, h = float(row[2]), float(row[3]), float(row[4]), float(row[5])
        mark, label_class = int(row[6]), int(row[7])
        if mark == 1 and label_class == _PEDESTRIAN_CLASS and w > 0 and h > 0:
            by_frame[frame_1based - 1].append((track_id, Box(x, y, x + w, y + h)))
    return MotSequenceTruth(width=width, height=height, boxes_by_frame=dict(by_frame))


def iou_distance_matrix(
    gt_boxes: Sequence[Box], hyp_boxes: Sequence[Box], *, max_distance: float = _MOT_MAX_IOU_DIST
) -> NDArray[np.float64]:
    """Build MOTChallenge pairwise (1 - IoU) cost matrix, gating distances above max_distance with NaN."""
    matrix = np.full((len(gt_boxes), len(hyp_boxes)), np.nan, dtype=np.float64)
    if not gt_boxes or not hyp_boxes:
        return matrix
    gt_arr = np.array([[b.x1, b.y1, b.x2, b.y2] for b in gt_boxes], dtype=np.float64)
    hyp_arr = np.array([[b.x1, b.y1, b.x2, b.y2] for b in hyp_boxes], dtype=np.float64)
    ix1 = np.maximum(gt_arr[:, None, 0], hyp_arr[None, :, 0])
    iy1 = np.maximum(gt_arr[:, None, 1], hyp_arr[None, :, 1])
    ix2 = np.minimum(gt_arr[:, None, 2], hyp_arr[None, :, 2])
    iy2 = np.minimum(gt_arr[:, None, 3], hyp_arr[None, :, 3])
    inter = np.maximum(ix2 - ix1, 0.0) * np.maximum(iy2 - iy1, 0.0)
    gt_area = (gt_arr[:, 2] - gt_arr[:, 0]) * (gt_arr[:, 3] - gt_arr[:, 1])
    hyp_area = (hyp_arr[:, 2] - hyp_arr[:, 0]) * (hyp_arr[:, 3] - hyp_arr[:, 1])
    union = gt_area[:, None] + hyp_area[None, :] - inter
    valid = union > 0.0
    distances = np.full_like(inter, np.nan)
    distances[valid] = 1.0 - (inter[valid] / union[valid])
    distances[distances > max_distance] = np.nan
    return distances


def update_accumulator(acc: Any, gt_rows: list[tuple[int, Box]], tracks: Sequence[Track]) -> None:
    gt_ids = [tid for tid, _ in gt_rows]
    gt_boxes = [box for _, box in gt_rows]
    hyp_ids = [track.track_id for track in tracks]
    hyp_boxes = [track.box for track in tracks]
    acc.update(gt_ids, hyp_ids, iou_distance_matrix(gt_boxes, hyp_boxes))


def summarize_accumulator(
    acc: Any, tracker_name: str, *, sequence: str, detector: str, stride: int, frames: int
) -> dict[str, Any]:
    mh = mm.metrics.create()
    summary = mh.compute(acc, metrics=["mota", "idf1", "num_switches", "num_objects"], name=tracker_name)
    row = summary.iloc[0]
    return {
        "sequence": sequence,
        "detector": detector,
        "tracker": tracker_name,
        "stride": stride,
        "frames": frames,
        "mota": round(float(row["mota"]), 4),
        "idf1": round(float(row["idf1"]), 4),
        "idSwitches": int(row["num_switches"]),
        "gtDetections": int(row["num_objects"]),
    }


def _step_trackers(
    trackers_map: dict[str, Any],
    accs: dict[str, Any],
    *,
    frame_dets: Sequence[Detection],
    usable: bool,
    scaled_gt: list[tuple[int, Box]],
    confidence: float,
) -> None:
    for name, tracker in trackers_map.items():
        if not usable:
            update_accumulator(accs[name], scaled_gt, [])
            continue
        filtered = list(frame_dets) if name == "bytetrack" else [d for d in frame_dets if d.confidence >= confidence]
        update_accumulator(accs[name], scaled_gt, tracker.update(filtered))


def evaluate_mot17_trackers(
    video_path: Path,
    truth: MotSequenceTruth,
    settings: Settings,
    options: MotEvalOptions | None = None,
) -> list[dict[str, Any]]:
    """Evaluate one or more trackers in a single detector pass over a MOT17 video."""
    opts = options or MotEvalOptions()
    detector = detector_for(
        opts.detector_name,
        settings.model_path,
        detection_confidence(opts.confidence, "bytetrack" if "bytetrack" in opts.trackers else opts.trackers[0]),
        nms_iou=opts.nms_iou,
    )
    instances = {name: tracker_for(name, confidence=opts.confidence) for name in opts.trackers}
    accs = {name: mm.MOTAccumulator(auto_id=True) for name in opts.trackers}
    evaluated = 0
    scale: tuple[float, float] | None = None

    for frame in iter_frames(video_path, settings.video_limits, stride=opts.stride):
        if scale is None:
            fh, fw = frame.image.shape[:2]
            scale = (fw / truth.width, fh / truth.height)
        detected = detector.detect(frame)
        scaled_gt = [
            (tid, Box(b.x1 * scale[0], b.y1 * scale[1], b.x2 * scale[0], b.y2 * scale[1]))
            for tid, b in truth.boxes_by_frame.get(frame.index, [])
        ]
        _step_trackers(
            instances,
            accs,
            frame_dets=detected.detections,
            usable=detected.usable,
            scaled_gt=scaled_gt,
            confidence=opts.confidence,
        )
        evaluated += 1

    seq_name = video_path.stem.replace("-raw", "")
    return [
        summarize_accumulator(
            accs[name], name, sequence=seq_name, detector=opts.detector_name, stride=opts.stride, frames=evaluated
        )
        for name in opts.trackers
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sequences", nargs="+", default=["MOT17-09-FRCNN", "MOT17-02-FRCNN", "MOT17-04-FRCNN"])
    parser.add_argument("--trackers", nargs="+", default=["greedy", "sort", "bytetrack"])
    parser.add_argument("--detector", default="yolox")
    parser.add_argument("--stride", type=int, default=2)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    root = Path.cwd()
    settings = Settings.from_env(root=root)
    mot_dir = root / "data" / "mot17"
    labels_zip = mot_dir / "MOT17Labels.zip"
    rows: list[dict[str, Any]] = []
    for seq in args.sequences:
        truth = load_mot17_truth(labels_zip, seq)
        video = mot_dir / f"{seq}-raw.mp4"
        results = evaluate_mot17_trackers(
            video,
            truth,
            settings,
            MotEvalOptions(detector_name=args.detector, trackers=args.trackers, stride=args.stride),
        )
        rows.extend(results)
        for result in results:
            sys.stdout.write(json.dumps(result) + "\n")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
