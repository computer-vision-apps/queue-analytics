"""Fixed-background baseline for a verified-empty, static camera view."""

import cv2
import numpy as np

from queue_analytics.vision.detector import Detector
from queue_analytics.vision.motion import MotionConfig, MotionDetector
from queue_analytics.vision.types import FrameDetections, Image, VideoFrame

_REFERENCE_THRESHOLD = 28
_MIN_HOG_WIDTH = 64
_MIN_HOG_HEIGHT = 128
_DEFAULT_PERSON_SCORE = 0.25


def _create_hog() -> cv2.HOGDescriptor:
    hog = cv2.HOGDescriptor()
    hog.setSVMDetector(np.asarray(cv2.HOGDescriptor.getDefaultPeopleDetector(), dtype=np.float32))
    return hog


class ReferenceDetector(MotionDetector):
    name = "reference"

    def __init__(
        self,
        config: MotionConfig,
        *,
        person_detector: Detector | None = None,
        min_person_score: float = _DEFAULT_PERSON_SCORE,
    ) -> None:
        super().__init__(config)
        self._reference: Image | None = None
        self._person_detector = person_detector
        self._min_person_score = min_person_score
        self._hog: cv2.HOGDescriptor | None = None

    def reset(self) -> None:
        self._reference = None
        if self._person_detector is not None:
            self._person_detector.reset()

    def _has_people(self, frame: VideoFrame) -> bool:
        if self._person_detector is not None:
            checked = self._person_detector.detect(frame)
            return not checked.usable or any(d.confidence >= self._min_person_score for d in checked.detections)
        height, width = frame.image.shape[:2]
        if height < _MIN_HOG_HEIGHT or width < _MIN_HOG_WIDTH:
            return False
        if self._hog is None:
            self._hog = _create_hog()
        rects, _ = self._hog.detectMultiScale(frame.image, winStride=(8, 8), padding=(4, 4), scale=1.05)
        return len(rects) > 0

    def detect(self, frame: VideoFrame) -> FrameDetections:
        image = frame.image
        if float(image.mean()) < self._config.min_mean_brightness:
            return FrameDetections([], False, "obstructed")
        if self._reference is None:
            if self._has_people(frame):
                return FrameDetections([], False, "non_empty_calibration")
            self._reference = image.copy()
            return FrameDetections([], False, "calibrating")
        difference = cv2.absdiff(image, self._reference)
        foreground = np.max(difference, axis=2) > _REFERENCE_THRESHOLD
        if float(foreground.mean()) > self._config.max_foreground_fraction:
            return FrameDetections([], False, "global_change")
        return FrameDetections(self._boxes(foreground, image.shape[:2]))
