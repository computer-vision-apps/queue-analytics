"""Normalize a global exposure change before frozen background subtraction."""

from dataclasses import replace
from typing import cast

import cv2
import numpy as np
import numpy.typing as npt

from queue_analytics.vision.motion import MotionConfig, MotionDetector
from queue_analytics.vision.types import FrameDetections, Image, VideoFrame

_GRID = (32, 18)
_MIN_GAIN, _MAX_GAIN = 0.45, 1.55
_TILE_TOLERANCE = 8  # gray levels after correction
_MIN_AGREEMENT = 0.70


class ExposureFrozenDetector(MotionDetector):
    name = "exposure_frozen"

    def __init__(self, config: MotionConfig) -> None:
        super().__init__(config, freeze_after=config.warmup_frames)
        self._reference: npt.NDArray[np.float32] | None = None

    def reset(self) -> None:
        super().reset()
        self._reference = None

    def detect(self, frame: VideoFrame) -> FrameDetections:
        tile_colors = cv2.resize(frame.image, _GRID, interpolation=cv2.INTER_AREA)
        tiles = cv2.cvtColor(tile_colors, cv2.COLOR_BGR2GRAY).astype(np.float32)
        if float(tiles.mean()) < self._config.min_mean_brightness:
            return FrameDetections([], False, "obstructed")

        reference = self._reference
        if reference is None:
            self._reference = tiles
            return super().detect(frame)

        # Most tiles must still look like the original background after a single gain correction.
        # A stationary person can change some tiles without changing the median or entering the background.
        gain = float(np.median(tiles / np.maximum(reference, 1)))
        if not _MIN_GAIN <= gain <= _MAX_GAIN or not self._agrees(tiles, reference, gain):
            return FrameDetections([], False, "global_change")

        corrected = cast(Image, cv2.convertScaleAbs(frame.image, alpha=1 / gain))
        return super().detect(replace(frame, image=corrected))

    @staticmethod
    def _agrees(
        tiles: npt.NDArray[np.float32], reference: npt.NDArray[np.float32], gain: float,
    ) -> bool:
        return bool(np.mean(np.abs(tiles / gain - reference) <= _TILE_TOLERANCE) >= _MIN_AGREEMENT)
