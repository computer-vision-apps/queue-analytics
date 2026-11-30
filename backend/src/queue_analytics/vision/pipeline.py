"""Per-run detector, tracker, queue engine and ephemeral preview."""

import statistics
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import cv2

from queue_analytics.domain.engine import Frame, Observation, QueueEngine, QueueRules, Reading
from queue_analytics.domain.geometry import Point
from queue_analytics.vision.byte_tracker import DEFAULT_LOW_THRESHOLD, ByteTracker
from queue_analytics.vision.detector import Detector
from queue_analytics.vision.exposure import ExposureFrozenDetector
from queue_analytics.vision.motion import MotionConfig, MotionDetector
from queue_analytics.vision.reference import ReferenceDetector
from queue_analytics.vision.sort_tracker import SortTracker
from queue_analytics.vision.tracker import IouTracker, Tracker, TrackerConfig
from queue_analytics.vision.types import FrameDetections, Track, VideoFrame
from queue_analytics.vision.yolox import ModelError, OnnxruntimeYoloxDetector, YoloxDetector

_MAX_DETECTIONS = 64
_DEFAULT_NMS_IOU = 0.45
_REFERENCE_PERSON_SCORE = 0.25


def tracker_for(name: str, *, confidence: float = 0.30) -> Tracker:
    if name == "greedy":
        return IouTracker(TrackerConfig(iou_threshold=0.15, max_age=6, min_hits=2, distance_gate=1.1))
    if name == "sort":
        return SortTracker(TrackerConfig(iou_threshold=0.20, max_age=8, min_hits=2))
    if name == "bytetrack":
        return ByteTracker(
            TrackerConfig(iou_threshold=0.20, max_age=12, min_hits=2),
            high_threshold=confidence,
            low_threshold=min(DEFAULT_LOW_THRESHOLD, confidence),
            second_iou_threshold=0.25,
        )
    raise ValueError("unknown tracker")


def detection_confidence(confidence: float, tracker_name: str) -> float:
    """Return the detector score threshold needed before tracking (lower for ByteTrack Pass 2)."""
    return min(confidence, DEFAULT_LOW_THRESHOLD) if tracker_name == "bytetrack" else confidence


def latency_summary(samples: Sequence[float]) -> tuple[float, float] | None:
    """Return rounded (p50, p95) latency in milliseconds, or None when empty."""
    if not samples:
        return None
    ordered = sorted(samples)
    p50 = statistics.median(ordered)
    p95 = ordered[int(0.95 * (len(ordered) - 1))]
    return round(p50, 3), round(p95, 3)


def detector_for(
    name: str,
    model: Path,
    confidence: float,
    *,
    nms_iou: float = _DEFAULT_NMS_IOU,
    use_onnxruntime: bool = True,
) -> Detector:
    config = MotionConfig()
    if name == "yolox":
        if use_onnxruntime:
            return OnnxruntimeYoloxDetector(model, score_threshold=confidence, nms_threshold=nms_iou)
        return YoloxDetector(model, score_threshold=confidence, nms_threshold=nms_iou)
    if name == "reference":
        person: Detector | None = None
        if model.is_file():
            try:
                person = OnnxruntimeYoloxDetector(
                    model, score_threshold=min(confidence, _REFERENCE_PERSON_SCORE), nms_threshold=nms_iou
                )
            except ModelError:
                person = None
        return ReferenceDetector(config, person_detector=person)
    if name == "frozen":
        return MotionDetector(config, freeze_after=config.warmup_frames)
    if name == "exposure_frozen":
        return ExposureFrozenDetector(config)
    if name == "motion":
        return MotionDetector(config)
    raise ValueError("unknown detector")


@dataclass(frozen=True, slots=True)
class FrameResult:
    reading: Reading
    tracks: tuple[Track, ...]
    detected: FrameDetections
    latency_ms: float = 0.0
    in_queue: frozenset[int] = frozenset()


class Pipeline:
    def __init__(
        self,
        detector: Detector,
        rules: QueueRules,
        *,
        confidence: float = 0.30,
        tracker: Tracker | None = None,
    ) -> None:
        self.detector = detector
        self.tracker: Tracker = tracker if tracker is not None else tracker_for("greedy", confidence=confidence)
        self.engine = QueueEngine(rules)
        self.confidence = confidence
        self._last_usable: float | None = None

    def accept(self, frame: VideoFrame) -> FrameResult:
        started = time.perf_counter()
        detected = self.detector.detect(frame)
        height, width = frame.image.shape[:2]
        tracks: tuple[Track, ...] = ()
        if detected.usable:
            if self._last_usable is None or frame.media_seconds - self._last_usable > self.engine.rules.max_gap:
                self.tracker.reset()
            self._last_usable = frame.media_seconds
            boxes = sorted(detected.detections, key=lambda d: -d.confidence)[:_MAX_DETECTIONS]
            min_score = self.tracker.low_threshold if isinstance(self.tracker, ByteTracker) else self.confidence
            tracks = tuple(self.tracker.update([box for box in boxes if box.confidence >= min_score]))
        observations = tuple(
            Observation(t.track_id, Point(t.box.foot.x / width, t.box.foot.y / height), t.confidence) for t in tracks
        )
        reading = self.engine.accept(Frame(frame.index, frame.media_seconds, observations, detected.usable))
        return FrameResult(
            reading,
            tracks,
            detected,
            1_000.0 * (time.perf_counter() - started),
            self.engine.in_queue_ids(),
        )


def preview(frame: VideoFrame, rules: QueueRules, tracks: tuple[Track, ...]) -> bytes:
    image = frame.image.copy()
    height, width = image.shape[:2]

    def pixel(point: Point) -> tuple[int, int]:
        return round(point.x * (width - 1)), round(point.y * (height - 1))

    for a, b in zip(rules.polygon, (*rules.polygon[1:], rules.polygon[0]), strict=True):
        cv2.line(image, pixel(a), pixel(b), (245, 203, 60), 2)
    line = rules.service
    cv2.line(image, pixel(line.a), pixel(line.b), (80, 215, 255), 3)
    x, y = (line.a.x + line.b.x) / 2, (line.a.y + line.b.y) / 2
    dx, dy = line.inward_normal()
    cv2.arrowedLine(image, pixel(Point(x, y)), pixel(Point(x + dx * 0.08, y + dy * 0.08)), (80, 215, 255), 2)
    for item in tracks:
        box = item.box
        cv2.rectangle(image, (round(box.x1), round(box.y1)), (round(box.x2), round(box.y2)), (143, 245, 160), 2)
    ok, data = cv2.imencode(".jpg", image)
    return bytes(data.tobytes()) if ok else b""
