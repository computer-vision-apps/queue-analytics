"""Per-run detector, tracker, queue engine and ephemeral preview."""

from dataclasses import dataclass
from pathlib import Path

import cv2

from queue_analytics.domain.engine import Frame, Observation, QueueEngine, QueueRules, Reading
from queue_analytics.domain.geometry import Point
from queue_analytics.vision.detector import Detector
from queue_analytics.vision.exposure import ExposureFrozenDetector
from queue_analytics.vision.motion import MotionConfig, MotionDetector
from queue_analytics.vision.reference import ReferenceDetector
from queue_analytics.vision.tracker import IouTracker, TrackerConfig
from queue_analytics.vision.types import FrameDetections, Track, VideoFrame
from queue_analytics.vision.yolox import YoloxDetector

_MAX_DETECTIONS = 64


def detector_for(name: str, model: Path, confidence: float) -> Detector:
    config = MotionConfig()
    if name == "yolox":
        return YoloxDetector(model, score_threshold=confidence)
    if name == "reference":
        return ReferenceDetector(config)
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


class Pipeline:
    def __init__(self, detector: Detector, rules: QueueRules, *, confidence: float = 0.30) -> None:
        self.detector = detector
        self.tracker = IouTracker(TrackerConfig(iou_threshold=0.15, max_age=6, min_hits=2, distance_gate=1.1))
        self.engine = QueueEngine(rules)
        self.confidence = confidence
        self._last_usable: float | None = None

    def accept(self, frame: VideoFrame) -> FrameResult:
        detected = self.detector.detect(frame)
        height, width = frame.image.shape[:2]
        tracks: tuple[Track, ...] = ()
        if detected.usable:
            if self._last_usable is None or frame.media_seconds - self._last_usable > self.engine.rules.max_gap:
                self.tracker.reset()
            self._last_usable = frame.media_seconds
            boxes = sorted(detected.detections, key=lambda d: -d.confidence)[:_MAX_DETECTIONS]
            tracks = tuple(self.tracker.update([box for box in boxes if box.confidence >= self.confidence]))
        observations = tuple(
            Observation(t.track_id, Point(t.box.foot.x / width, t.box.foot.y / height), t.confidence) for t in tracks
        )
        reading = self.engine.accept(Frame(frame.index, frame.media_seconds, observations, detected.usable))
        return FrameResult(reading, tracks, detected)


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
