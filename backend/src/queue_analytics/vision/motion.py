"""Classical baseline: background subtraction (MOG2) and contours.

Known weaknesses, all measured in docs/architecture.md: a person who stops is absorbed into the background,
people who overlap merge into one blob, and a global lighting change fools the model until it re-learns.
Frames that cannot be judged are reported as unusable rather than as empty scenes.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from queue_analytics.vision.types import Box, Detection, FrameDetections, VideoFrame

_FOREGROUND = 200  # MOG2 marks shadows as 127 and definite foreground as 255
_RELEARN_RATE = 0.1
MAX_CLOSE_FRACTION = 0.5  # of frame height


@dataclass(frozen=True, slots=True)
class MotionConfig:
    history: int = 300
    var_threshold: float = 32.0
    min_area_fraction: float = 0.003
    max_foreground_fraction: float = 0.30
    warmup_frames: int = 10
    min_mean_brightness: float = 18.0
    close_kernel: int = 9
    # A new colour counts as background once it holds more than (1 - ratio) of the model. MOG2's default of 0.9
    # absorbs a person who stops within a few frames; 0.5 with a fixed learning rate takes ~0.7 * history frames.
    background_ratio: float = 0.5
    # Blobs shorter than this share of the frame height are not people: ground shadows and speckle split off
    # from a walker otherwise become a second track and a duplicate count.
    min_height_fraction: float = 0.15
    # Closing with a tall kernel bridges the vertical gaps inside one silhouette (torso/legs where the clothes
    # match the floor) so a single walker is not reported as two stacked boxes.
    close_height_fraction: float = 0.08

    def __post_init__(self) -> None:
        valid = (
            self.history >= 1
            and 0 <= self.close_height_fraction <= MAX_CLOSE_FRACTION
            and 0 <= self.min_height_fraction <= 1
            and 0 < self.background_ratio <= 1
            and self.var_threshold > 0
            and self.min_area_fraction >= 0
            and 0 < self.max_foreground_fraction <= 1
            and self.warmup_frames >= 0
            and self.close_kernel >= 1
        )
        if not valid:
            raise ValueError("invalid motion detector configuration")


class MotionDetector:
    name = "motion"

    def __init__(self, config: MotionConfig, *, freeze_after: int | None = None) -> None:
        self._config = config
        self._freeze_after = freeze_after
        self._seen = 0
        self._model = self._new_model()
        self._open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self._closers: dict[int, np.ndarray] = {}

    def _closing_kernel(self, frame_height: int) -> np.ndarray:
        if frame_height not in self._closers:
            tall = max(round(self._config.close_height_fraction * frame_height), 1)
            self._closers[frame_height] = cv2.getStructuringElement(
                cv2.MORPH_ELLIPSE, (self._config.close_kernel, max(tall, self._config.close_kernel))
            )
        return self._closers[frame_height]

    def _new_model(self) -> cv2.BackgroundSubtractorMOG2:
        model = cv2.createBackgroundSubtractorMOG2(
            history=self._config.history, varThreshold=self._config.var_threshold, detectShadows=True
        )
        model.setBackgroundRatio(self._config.background_ratio)
        return model

    def reset(self) -> None:
        self._seen = 0
        self._model = self._new_model()

    def detect(self, frame: VideoFrame) -> FrameDetections:
        image = frame.image
        if float(image.mean()) < self._config.min_mean_brightness:
            return FrameDetections([], usable=False, reason="obstructed")  # the model is left untouched
        frozen = self._freeze_after is not None and self._seen >= self._freeze_after
        mask = self._model.apply(image, learningRate=0.0 if frozen else 1.0 / self._config.history)
        self._seen += 1
        if self._seen <= self._config.warmup_frames:
            return FrameDetections([], usable=False, reason="calibrating")
        foreground = mask > _FOREGROUND
        if float(foreground.mean()) > self._config.max_foreground_fraction:
            if not frozen:
                self._model.apply(image, learningRate=_RELEARN_RATE)  # re-learn quickly after a global change
            return FrameDetections([], usable=False, reason="global_change")
        return FrameDetections(self._boxes(foreground, image.shape[:2]))

    def _boxes(self, foreground: np.ndarray, shape: tuple[int, int]) -> list[Detection]:
        # Close first: a low-contrast limb has a speckled mask, and opening first would cut it off the body.
        cleaned = cv2.morphologyEx(foreground.astype(np.uint8) * 255, cv2.MORPH_CLOSE, self._closing_kernel(shape[0]))
        cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, self._open)
        contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        minimum = self._config.min_area_fraction * shape[0] * shape[1]
        min_height = self._config.min_height_fraction * shape[0]
        found: list[Detection] = []
        for contour in contours:
            area = float(cv2.contourArea(contour))
            x, y, w, h = cv2.boundingRect(contour)
            if area < minimum or h < min_height:
                continue
            fill = min(area / max(w * h, 1), 1.0)
            found.append(Detection(Box(float(x), float(y), float(x + w), float(y + h)), round(0.5 + 0.5 * fill, 3)))
        return sorted(found, key=lambda d: (d.box.x1, d.box.y1))
