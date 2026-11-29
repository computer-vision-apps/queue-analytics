"""Signed-side geometry for an oriented doorway line.

The side of a point comes from the 2D cross product of the line direction and the vector to the point.
Image coordinates grow downward, so a positive cross product is on the right-hand side of travel from
``a`` to ``b`` as it appears on screen. ``entry_side`` says which of those two sides is inside the store.
"""

import math
from dataclasses import dataclass
from enum import StrEnum

MIN_NORMALIZED_LENGTH = 0.05


class LineError(ValueError):
    """The line cannot be used to count crossings."""


class EntrySide(StrEnum):
    LEFT = "left"
    RIGHT = "right"


class Zone(StrEnum):
    INSIDE = "inside"
    OUTSIDE = "outside"
    BAND = "band"
    OFF_SPAN = "off_span"


@dataclass(frozen=True, slots=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class OrientedLine:
    a: Point
    b: Point
    entry_side: EntrySide

    def __post_init__(self) -> None:
        if self.a == self.b:
            raise LineError("line endpoints must be distinct")

    @classmethod
    def from_normalized(cls, a: Point, b: Point, entry_side: EntrySide, frame_size: tuple[int, int]) -> "OrientedLine":
        width, height = frame_size
        return cls(Point(a.x * width, a.y * height), Point(b.x * width, b.y * height), entry_side)

    @property
    def length(self) -> float:
        return math.hypot(self.b.x - self.a.x, self.b.y - self.a.y)

    def signed_distance(self, point: Point) -> float:
        """Perpendicular distance in the line's units. Positive means the inside of the store."""
        dx, dy = self.b.x - self.a.x, self.b.y - self.a.y
        cross = dx * (point.y - self.a.y) - dy * (point.x - self.a.x)
        sign = 1.0 if self.entry_side is EntrySide.RIGHT else -1.0
        return sign * cross / self.length

    def inward_normal(self) -> tuple[float, float]:
        """Unit vector perpendicular to the line that points toward the inside of the store."""
        dx, dy = self.b.x - self.a.x, self.b.y - self.a.y
        sign = 1.0 if self.entry_side is EntrySide.RIGHT else -1.0
        return (-sign * dy / self.length, sign * dx / self.length)

    def projection(self, point: Point) -> float:
        """Position along the line: 0 at ``a``, 1 at ``b``, outside that range past the door's ends."""
        dx, dy = self.b.x - self.a.x, self.b.y - self.a.y
        return ((point.x - self.a.x) * dx + (point.y - self.a.y) * dy) / (self.length**2)

    def classify(self, point: Point, band: float, span_margin: float) -> Zone:
        """Place a point in one of the disjoint zones. A band edge counts as stable, not as band."""
        position = self.projection(point)
        if position < -span_margin or position > 1 + span_margin:
            return Zone.OFF_SPAN
        distance = self.signed_distance(point)
        if abs(distance) < band:
            return Zone.BAND
        return Zone.INSIDE if distance > 0 else Zone.OUTSIDE


def validate_normalized_line(a: Point, b: Point) -> None:
    """Reject a line that is outside the frame, degenerate or too short to be a doorway."""
    if not all(0.0 <= value <= 1.0 for value in (a.x, a.y, b.x, b.y)):
        raise LineError("line endpoints must be inside the frame (0 to 1)")
    if a == b:
        raise LineError("line endpoints must be distinct")
    if math.hypot(b.x - a.x, b.y - a.y) < MIN_NORMALIZED_LENGTH:
        raise LineError("line is too short to be a doorway")
