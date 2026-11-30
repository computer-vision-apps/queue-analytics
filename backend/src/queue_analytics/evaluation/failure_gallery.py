"""Generate real-clip failure gallery frames with pixelated heads for honest error reporting."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import cv2

from queue_analytics.evaluation.mot_eval import load_mot17_truth
from queue_analytics.settings import Settings
from queue_analytics.vision.decode import iter_frames, probe_video
from queue_analytics.vision.pipeline import detection_confidence, detector_for, tracker_for
from queue_analytics.vision.types import Box, Image

_MIN_PIXELATE_PX = 2


@dataclass(frozen=True, slots=True)
class FailureCase:
    filename: str
    clip_id: str
    detector: str
    tracker: str
    target_seconds: float
    title: str
    reason: str
    metric_note: str
    extra_bands: tuple[tuple[float, float, float, float], ...] = ()


CASES: tuple[FailureCase, ...] = (
    FailureCase(
        filename="reference_non_empty_reject.jpg",
        clip_id="tarragona_queue",
        detector="reference",
        tracker="bytetrack",
        target_seconds=26.5,
        title="Occupied initial frame blocks fixed-background calibration",
        reason="ReferenceDetector refuses to learn a background when people already stand inside frame 0.",
        metric_note="Usable seconds: 0/79 across frozen test clips (non_empty_calibration).",
        extra_bands=((0.0, 0.08, 1.0, 0.56),),
    ),
    FailureCase(
        filename="motion_global_sway.jpg",
        clip_id="tarragona_queue",
        detector="motion",
        tracker="bytetrack",
        target_seconds=28.0,
        title="Handheld camera sway triggers global-change rejection in MOG2",
        reason="Slight camera movement creates >30% foreground pixels, dropping 6 of 7 seconds as unusable.",
        metric_note="tarragona_queue usable seconds under motion baseline: 1/7.",
        extra_bands=((0.0, 0.08, 1.0, 0.56),),
    ),
    FailureCase(
        filename="yolox_dense_occlusion.jpg",
        clip_id="minsk_queue_1",
        detector="yolox",
        tracker="bytetrack",
        target_seconds=5.0,
        title="Heavy occlusion in densely packed outdoor queue",
        reason="Shoulder-to-shoulder overlap at oblique eye-level hides back-row queue members from YOLOX.",
        metric_note="minsk_queue_1 Queue MAE: 14.92 people (yolox + bytetrack).",
        extra_bands=((0.0, 0.25, 1.0, 0.62),),
    ),
    FailureCase(
        filename="yolox_plaza_scale_miss.jpg",
        clip_id="MOT17-04-FRCNN",
        detector="yolox",
        tracker="bytetrack",
        target_seconds=15.0,
        title="Small distant pedestrians missed and transient influx biases Little's law",
        reason=(
            "Overhead plaza scale shrinks distant walkers below 640px detector detail; "
            "transient arrival surge inflates W = L / lambda."
        ),
        metric_note="MOT17-04-FRCNN IDF1: 0.562, Wait bias: +59.5 s (non-steady state).",
        extra_bands=(),
    ),
)


def pixelate_region(image: Image, bounds: tuple[int, int, int, int], *, block: int = 12) -> None:
    """Apply coarse block mosaic in-place to anonymize head/face regions."""
    x1, y1, x2, y2 = bounds
    height, width = image.shape[:2]
    cx1, cy1 = max(0, x1), max(0, y1)
    cx2, cy2 = min(width, x2), min(height, y2)
    if cx2 - cx1 < _MIN_PIXELATE_PX or cy2 - cy1 < _MIN_PIXELATE_PX:
        return
    roi = image[cy1:cy2, cx1:cx2]
    small_w = max(_MIN_PIXELATE_PX, (cx2 - cx1) // block)
    small_h = max(_MIN_PIXELATE_PX, (cy2 - cy1) // block)
    tiny = cv2.resize(roi, (small_w, small_h), interpolation=cv2.INTER_LINEAR)
    mosaic = cv2.resize(tiny, (cx2 - cx1, cy2 - cy1), interpolation=cv2.INTER_NEAREST)
    image[cy1:cy2, cx1:cx2] = mosaic


def anonymize_frame_heads(
    image: Image, boxes: list[Box], *, extra_bands: tuple[tuple[float, float, float, float], ...] = ()
) -> None:
    """Pixelate head regions for all person boxes plus Haar face detections and crowded horizon bands."""
    height, width = image.shape[:2]
    for box in boxes:
        head_bottom = box.y1 + max(box.height * 0.36, 12.0)
        pad_x = box.width * 0.12
        pixelate_region(
            image,
            (round(box.x1 - pad_x), round(box.y1 - 4), round(box.x2 + pad_x), round(head_bottom)),
            block=10,
        )
    haar_dir = Path(str(cv2.__file__)).resolve().parent / "data"
    for cascade_name in ("haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml"):
        xml = haar_dir / cascade_name
        if not xml.is_file():
            continue
        clf = cv2.CascadeClassifier(str(xml))
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        for fx, fy, fw, fh in clf.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(14, 14)):
            pixelate_region(image, (int(fx) - 4, int(fy) - 4, int(fx + fw) + 4, int(fy + fh) + 4), block=10)
    for rx1, ry1, rx2, ry2 in extra_bands:
        pixelate_region(
            image,
            (round(rx1 * width), round(ry1 * height), round(rx2 * width), round(ry2 * height)),
            block=12,
        )


def _draw_case_overlay(
    image: Image, clip: dict[str, Any], boxes: list[Box], status_label: str
) -> None:
    height, width = image.shape[:2]
    poly = [(round(x * (width - 1)), round(y * (height - 1))) for x, y in clip["polygon"]]
    for a, b in zip(poly, (*poly[1:], poly[0]), strict=True):
        cv2.line(image, a, b, (245, 203, 60), 2)
    for box in boxes:
        cv2.rectangle(image, (round(box.x1), round(box.y1)), (round(box.x2), round(box.y2)), (143, 245, 160), 2)
    cv2.rectangle(image, (0, 0), (width, 34), (16, 36, 40), -1)
    cv2.putText(image, status_label, (12, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (235, 250, 246), 2, cv2.LINE_AA)


def _anon_boxes(
    frame: Any, clip: dict[str, Any], info: Any, person_det: Any, *, workspace: Path
) -> list[Box]:
    boxes = [d.box for d in person_det.detect(frame).detections]
    labels_zip = workspace / "data" / "mot17" / "MOT17Labels.zip"
    if clip["source"] != "mot17" or not labels_zip.is_file():
        return boxes
    mot_truth = load_mot17_truth(labels_zip, clip["id"])
    if mot_truth is None:
        return boxes
    sx, sy = info.width / mot_truth.width, info.height / mot_truth.height
    boxes.extend(
        Box(b.x1 * sx, b.y1 * sy, b.x2 * sx, b.y2 * sy)
        for _, b in mot_truth.boxes_by_frame.get(frame.index, [])
    )
    return boxes


def _render_case(
    case: FailureCase, clip: dict[str, Any], settings: Settings, person_det: Any, *, workspace: Path
) -> Image | None:
    video = workspace / "data" / clip["source"] / clip["file"]
    info = probe_video(video, settings.video_limits)
    detector = detector_for(case.detector, settings.model_path, detection_confidence(0.30, tracker_name=case.tracker))
    tracker = tracker_for(case.tracker, confidence=0.30)

    start_frame = max(0, int((case.target_seconds - 1.5) * info.fps))
    for frame in iter_frames(video, settings.video_limits, start=start_frame, stride=2):
        detected = detector.detect(frame)
        tracks = tracker.update(list(detected.detections)) if detected.usable else []
        ready = frame.media_seconds >= case.target_seconds or (
            not detected.usable and frame.media_seconds >= case.target_seconds - 0.5
        )
        if not ready:
            continue
        image = cast(Image, frame.image.copy())
        boxes = [t.box for t in tracks] if tracks else [d.box for d in detected.detections]
        anonymized = _anon_boxes(frame, clip, info, person_det, workspace=workspace)
        anonymize_frame_heads(image, [*boxes, *anonymized], extra_bands=case.extra_bands)
        reason = detected.reason or f"tracks={len(boxes)}"
        _draw_case_overlay(image, clip, boxes, f"{case.clip_id} | {case.detector}+{case.tracker} | {reason}")
        return image
    return None


def generate_failure_gallery(
    out_dir: Path,
    results_json: Path,
    truth_json: Path,
    *,
    root: Path | None = None,
    cases: Sequence[FailureCase] = CASES,
    person_detector: str = "yolox",
) -> list[dict[str, str]]:
    workspace = root or Path.cwd()
    settings = Settings.from_env(root=workspace)
    by_id = {c["id"]: c for c in json.loads(truth_json.read_text(encoding="utf-8"))["clips"]}
    person_det = detector_for(person_detector, settings.model_path, 0.15)
    out_dir.mkdir(parents=True, exist_ok=True)
    items: list[dict[str, str]] = []

    for case in cases:
        rendered = _render_case(case, by_id[case.clip_id], settings, person_det, workspace=workspace)
        if rendered is not None:
            cv2.imwrite(str(out_dir / case.filename), rendered, [cv2.IMWRITE_JPEG_QUALITY, 85])
            items.append(
                {
                    "image": case.filename,
                    "clipId": case.clip_id,
                    "detector": case.detector,
                    "tracker": case.tracker,
                    "title": case.title,
                    "reason": case.reason,
                    "metricNote": case.metric_note,
                }
            )

    if results_json.is_file():
        data = json.loads(results_json.read_text(encoding="utf-8"))
        data["failureGallery"] = items
        results_json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return items


if __name__ == "__main__":
    generate_failure_gallery(
        Path("docs/screenshots/failures"),
        Path("evaluation/results/real-results.json"),
        Path("evaluation/real_truth.json"),
    )
