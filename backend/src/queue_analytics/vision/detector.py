"""The detector contract. Detectors only report boxes; counting lives in the domain package."""

from typing import Protocol

from queue_analytics.vision.types import FrameDetections, VideoFrame


class Detector(Protocol):
    name: str

    def detect(self, frame: VideoFrame) -> FrameDetections: ...

    def reset(self) -> None:
        """Forget learned state (for example a background model) after a stream restart."""
        ...
