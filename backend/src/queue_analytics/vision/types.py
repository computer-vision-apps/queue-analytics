"""Value types shared by the decode, detect and track stages. Boxes are in frame pixels."""

from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

from queue_analytics.domain.geometry import Point

Image = npt.NDArray[np.uint8]
AnyArray = npt.NDArray[Any]


@dataclass(frozen=True, slots=True)
class Box:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    @property
    def center(self) -> Point:
        return Point((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    @property
    def foot(self) -> Point:
        """Bottom-centre: the best available stand-in for where the person touches the floor."""
        return Point((self.x1 + self.x2) / 2, self.y2)

    def shifted(self, dx: float, dy: float) -> "Box":
        return Box(self.x1 + dx, self.y1 + dy, self.x2 + dx, self.y2 + dy)


@dataclass(frozen=True, slots=True)
class Detection:
    box: Box
    confidence: float


@dataclass(frozen=True, slots=True)
class FrameDetections:
    """What a detector saw. ``usable=False`` means the frame could not be judged: that is not an empty scene."""

    detections: list[Detection]
    usable: bool = True
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class Track:
    track_id: int
    box: Box
    confidence: float
    hits: int


@dataclass(frozen=True, slots=True)
class VideoFrame:
    index: int
    image: Image
    media_seconds: float
