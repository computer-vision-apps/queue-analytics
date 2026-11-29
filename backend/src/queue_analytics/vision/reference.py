"""Fixed-background remedy for a known empty, static camera view."""

import cv2
import numpy as np

from queue_analytics.vision.motion import MotionConfig, MotionDetector
from queue_analytics.vision.types import FrameDetections, Image, VideoFrame

_REFERENCE_THRESHOLD = 28


class ReferenceDetector(MotionDetector):
    name = "reference"

    def __init__(self, config: MotionConfig) -> None:
        super().__init__(config)
        self._reference: Image | None = None

    def reset(self) -> None:
        self._reference = None

    def detect(self, frame: VideoFrame) -> FrameDetections:
        image = frame.image
        if float(image.mean()) < self._config.min_mean_brightness:
            return FrameDetections([], False, "obstructed")
        if self._reference is None:
            self._reference = image.copy()
            return FrameDetections([], False, "calibrating")
        difference = cv2.absdiff(image, self._reference)
        foreground = np.max(difference, axis=2) > _REFERENCE_THRESHOLD
        if float(foreground.mean()) > self._config.max_foreground_fraction:
            return FrameDetections([], False, "global_change")
        return FrameDetections(self._boxes(foreground, image.shape[:2]))
