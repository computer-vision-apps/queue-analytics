"""Generate real-clip failure gallery frames with pixelated heads for honest error reporting."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import cv2
import numpy as np

from queue_analytics.settings import Settings
from queue_analytics.vision.decode import iter_frames, probe_video
from queue_analytics.vision.pipeline import detection_confidence, detector_for, tracker_for
from queue_analytics.vision.types import Box, Image

_MIN_PIXELATE_PX = 2
_DIAGRAM_SIZE = (960, 540)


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
    diagram: bool = False


CASES: tuple[FailureCase, ...] = (
    FailureCase(
        filename="reference_non_empty_reject.jpg",
        clip_id="tarragona_queue",
        detector="reference",
        tracker="bytetrack",
        target_seconds=26.5,
        title="Occupied initial frame blocks fixed-background calibration",
        reason=(
            "ReferenceDetector refuses to learn a background when people already stand in frame 0 "
            "(Lluis tgn, CC BY-SA 4.0)."
        ),
        metric_note="Usable seconds: 0/79 across frozen test clips (non_empty_calibration).",
        extra_bands=((0.0, 0.04, 1.0, 0.56),),
    ),
    FailureCase(
        filename="motion_global_sway.jpg",
        clip_id="tarragona_queue",
        detector="motion",
        tracker="bytetrack",
        target_seconds=28.0,
        title="Handheld camera sway triggers global-change rejection in MOG2",
        reason=(
            "Slight camera movement creates >30% foreground pixels, dropping 6 of 7 seconds "
            "(Lluis tgn, CC BY-SA 4.0)."
        ),
        metric_note="tarragona_queue usable seconds under motion baseline: 1/7.",
        extra_bands=((0.0, 0.04, 1.0, 0.58),),
    ),
    FailureCase(
        filename="yolox_dense_occlusion.jpg",
        clip_id="minsk_queue_1",
        detector="yolox",
        tracker="bytetrack",
        target_seconds=5.0,
        title="Heavy occlusion in densely packed outdoor queue",
        reason=(
            "Shoulder-to-shoulder overlap at oblique eye-level hides rear queue members from YOLOX "
            "(Melirius, CC BY-SA 4.0)."
        ),
        metric_note="minsk_queue_1 Queue MAE: 14.92 people (yolox + bytetrack).",
        extra_bands=((0.0, 0.24, 1.0, 0.62),),
    ),
    FailureCase(
        filename="scale_and_surge_diagram.jpg",
        clip_id="scale_and_surge_diagram",
        detector="yolox",
        tracker="bytetrack",
        target_seconds=0.0,
        title="Distant pedestrian scale loss and Little's law surge overshoot",
        reason=(
            "640x640 letterboxing shrinks distant overhead pedestrians to <10 px width, "
            "while arrival bursts inflate W = L / lambda far above actual transit dwell (original diagram, MIT)."
        ),
        metric_note="Observed on offline MOT17 plaza sequences without redistributing MOT17 pixels.",
        diagram=True,
    ),
)


def _entry(case: FailureCase) -> dict[str, str]:
    return {
        "image": case.filename,
        "clipId": case.clip_id,
        "detector": case.detector,
        "tracker": case.tracker,
        "title": case.title,
        "reason": case.reason,
        "metricNote": case.metric_note,
    }


def catalog_entries(failures_dir: Path, cases: Sequence[FailureCase] = CASES) -> list[dict[str, str]]:
    """List the approved gallery cases whose image is already in ``failures_dir``, without rendering anything.

    A rebuilt results file carries these forward so the Evaluation screen never loses curated examples.
    """
    return [_entry(case) for case in cases if (failures_dir / case.filename).is_file()]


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


def _pixelate_haar_faces(image: Image) -> None:
    haar_dir = Path(str(cv2.__file__)).resolve().parent / "data"
    width = image.shape[1]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    flipped = cv2.flip(gray, 1)
    for cascade_name in ("haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml"):
        xml = haar_dir / cascade_name
        if not xml.is_file():
            continue
        clf = cv2.CascadeClassifier(str(xml))
        for fx, fy, fw, fh in clf.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(14, 14)):
            pixelate_region(image, (int(fx) - 6, int(fy) - 6, int(fx + fw) + 6, int(fy + fh) + 6), block=10)
        for fx, fy, fw, fh in clf.detectMultiScale(flipped, scaleFactor=1.1, minNeighbors=3, minSize=(14, 14)):
            rx = width - int(fx) - int(fw)
            pixelate_region(image, (rx - 6, int(fy) - 6, rx + int(fw) + 6, int(fy + fh) + 6), block=10)


def anonymize_frame_heads(
    image: Image, boxes: list[Box], *, extra_bands: tuple[tuple[float, float, float, float], ...] = ()
) -> None:
    """Pixelate head regions for all person boxes plus Haar face detections and crowded horizon bands."""
    height, width = image.shape[:2]
    for box in boxes:
        closeup = box.height >= height * 0.45
        head_frac = 0.55 if closeup else 0.42
        pad_frac = 0.28 if closeup else 0.18
        head_bottom = box.y1 + max(box.height * head_frac, 16.0)
        pad_x = box.width * pad_frac
        pixelate_region(
            image,
            (round(box.x1 - pad_x), round(box.y1 - 8), round(box.x2 + pad_x), round(head_bottom)),
            block=10,
        )
    _pixelate_haar_faces(image)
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


def _render_scale_and_surge_diagram() -> Image:
    """Draw an original schematic explaining scale resolution limits and burst Little's law overshoot."""
    width, height = _DIAGRAM_SIZE
    canvas = np.full((height, width, 3), (38, 34, 14), dtype=np.uint8)
    cv2.rectangle(canvas, (0, 0), (width, 40), (24, 53, 58), -1)
    cv2.putText(
        canvas,
        "Original Schematic | Distant Scale Limit & Little's Law Surge Bias (MIT)",
        (18, 27),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.64,
        (235, 250, 246),
        2,
        cv2.LINE_AA,
    )
    _draw_scale_panel(canvas)
    _draw_surge_panel(canvas)
    cv2.putText(
        canvas,
        "No third-party or MOT17 pixels exported. Offline MOT17 error notes come from metric logs.",
        (18, height - 16),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (191, 212, 206),
        1,
        cv2.LINE_AA,
    )
    return cast(Image, canvas)


def _draw_scale_panel(canvas: Image) -> None:
    cv2.rectangle(canvas, (20, 58), (468, 492), (56, 48, 22), -1)
    cv2.rectangle(canvas, (20, 58), (468, 492), (108, 108, 77), 1)
    cv2.putText(canvas, "1. 640x640 Downscaling Limit", (36, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (188, 231, 141), 2)
    cv2.putText(
        canvas, "1920x1080 -> 640x360 letterbox (1/3x)", (36, 118), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 244, 241), 1
    )
    cv2.rectangle(canvas, (64, 220), (144, 420), (160, 245, 143), 2)
    cv2.putText(canvas, "Near shopper", (52, 206), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (160, 245, 143), 1)
    cv2.putText(canvas, "180 px -> 60 px", (46, 448), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (230, 244, 241), 1)
    cv2.rectangle(canvas, (300, 250), (314, 286), (140, 224, 255), 2)
    cv2.putText(canvas, "Distant walker", (255, 232), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (140, 224, 255), 1)
    cv2.putText(canvas, "26 px -> 9 px (missed)", (232, 314), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (140, 224, 255), 1)
    cv2.putText(
        canvas, "Stride-32 cells miss small boxes", (36, 476), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (191, 212, 206), 1
    )


def _draw_surge_panel(canvas: Image) -> None:
    cv2.rectangle(canvas, (492, 58), (940, 492), (56, 48, 22), -1)
    cv2.rectangle(canvas, (492, 58), (940, 492), (108, 108, 77), 1)
    cv2.putText(canvas, "2. Non-Steady Arrival Surge", (508, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (188, 231, 141), 2)
    cv2.putText(
        canvas, "W = L / lambda assumes arrivals = exits", (508, 118), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 244, 241), 1
    )
    cv2.line(canvas, (530, 420), (910, 420), (191, 212, 206), 1)
    cv2.line(canvas, (530, 150), (530, 420), (191, 212, 206), 1)
    dwell_pts = np.array([(540, 382), (660, 378), (780, 374), (900, 376)], dtype=np.int32)
    wait_pts = np.array([(540, 380), (640, 320), (760, 210), (900, 185)], dtype=np.int32)
    cv2.polylines(canvas, [dwell_pts], False, (160, 245, 143), 3)
    cv2.polylines(canvas, [wait_pts], False, (140, 224, 255), 3)
    cv2.putText(canvas, "W = L/lambda (~73s)", (680, 178), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (140, 224, 255), 1)
    cv2.putText(canvas, "Actual transit (~14s)", (680, 360), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (160, 245, 143), 1)
    cv2.putText(
        canvas, "Surge inflates L above recent joins", (508, 476), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (191, 212, 206), 1
    )


def _render_case(
    case: FailureCase, clip: dict[str, Any] | None, settings: Settings, person_det: Any, *, workspace: Path
) -> Image | None:
    if case.diagram:
        return _render_scale_and_surge_diagram()
    if clip is None:
        return None
    if clip.get("source") == "mot17":
        raise ValueError("MOT17 clips cannot be rendered into the public failure gallery")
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
        anonymized = [d.box for d in person_det.detect(frame).detections]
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
        clip = None if case.diagram else by_id[case.clip_id]
        rendered = _render_case(case, clip, settings, person_det, workspace=workspace)
        if rendered is not None:
            cv2.imwrite(str(out_dir / case.filename), rendered, [cv2.IMWRITE_JPEG_QUALITY, 85])
            items.append(_entry(case))

    if results_json.is_file():
        data = json.loads(results_json.read_text(encoding="utf-8"))
        data["failureGallery"] = items
        with results_json.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(data, indent=2) + "\n")
        md_path = results_json.with_suffix(".md")
        if md_path.is_file():
            from queue_analytics.evaluation.real_report import render_real_markdown

            with md_path.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(render_real_markdown(data))
    return items


if __name__ == "__main__":
    generate_failure_gallery(
        Path("docs/screenshots/failures"),
        Path("evaluation/results/real-results.json"),
        Path("evaluation/real_truth.json"),
    )
