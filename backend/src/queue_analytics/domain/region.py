"""Normalized floor geometry, independent of the detector and transport."""

import itertools
import math

from queue_analytics.domain.geometry import LineError, OrientedLine, Point, validate_normalized_line

_EPS = 1e-9
_MIN_AREA = 0.005
_MIN_VERTICES = 3
_MAX_VERTICES = 16


class GeometryError(ValueError):
    """Queue geometry cannot be saved."""


def edges(polygon: tuple[Point, ...]) -> tuple[tuple[Point, Point], ...]:
    return tuple(itertools.pairwise((*polygon, polygon[0])))


def _turn(a: Point, b: Point, p: Point) -> float:
    return (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x)


def _distance(point: Point, a: Point, b: Point) -> float:
    dx, dy = b.x - a.x, b.y - a.y
    along = ((point.x - a.x) * dx + (point.y - a.y) * dy) / (dx * dx + dy * dy)
    fraction = max(0.0, min(1.0, along))
    return math.hypot(point.x - a.x - fraction * dx, point.y - a.y - fraction * dy)


def _intersects(first: tuple[Point, Point], second: tuple[Point, Point]) -> bool:
    a, b = first
    c, d = second
    if _turn(a, b, c) * _turn(a, b, d) < -(_EPS**2) and _turn(c, d, a) * _turn(c, d, b) < -(_EPS**2):
        return True
    return any(_distance(p, *line) <= _EPS for points, line in ((first, second), (second, first)) for p in points)


def _simple(polygon: tuple[Point, ...]) -> bool:
    sides = edges(polygon)
    for (i, a), (j, b) in itertools.combinations(enumerate(sides), 2):
        if j - i not in {1, len(sides) - 1} and _intersects(a, b):
            return False
    # Adjacent edges may touch at one point but may not reverse over each other.
    turns = itertools.pairwise((*sides, sides[0]))
    return not any(_distance(c, a, b) <= _EPS or _distance(a, b, c) <= _EPS for (a, b), (_, c) in turns)


def validate_polygon(polygon: tuple[Point, ...]) -> None:
    if not _MIN_VERTICES <= len(polygon) <= _MAX_VERTICES:
        raise GeometryError("queue polygon needs 3 to 16 vertices")
    if any(not (0 <= p.x <= 1 and 0 <= p.y <= 1) for p in polygon):
        raise GeometryError("queue polygon vertices must be in the frame")
    if len(set(polygon)) != len(polygon) or not _simple(polygon):
        raise GeometryError("queue polygon must be simple with distinct vertices")
    doubled_area = sum(a.x * b.y - b.x * a.y for a, b in edges(polygon))
    if abs(doubled_area) < 2 * _MIN_AREA:
        raise GeometryError("queue polygon area is too small")


def validate_service(line: OrientedLine) -> None:
    try:
        validate_normalized_line(line.a, line.b)
    except LineError as error:
        raise GeometryError("service line must be inside the frame and at least 0.05 long") from error


def region_side(polygon: tuple[Point, ...], point: Point, band: float) -> int:
    """Return +1 inside, -1 outside, or 0 near a boundary. Ray casting supports concave polygons."""
    sides = edges(polygon)
    if any(_distance(point, a, b) <= band for a, b in sides):
        return 0
    crossings = sum(
        (a.y > point.y) != (b.y > point.y) and point.x < a.x + (b.x - a.x) * (point.y - a.y) / (b.y - a.y)
        for a, b in sides
    )
    return 1 if crossings % 2 else -1


def till_crossing(line: OrientedLine, before: Point, after: Point) -> bool:
    """Check directed crossing on the finite segment, including its endpoints."""
    a, b = line.signed_distance(before), line.signed_distance(after)
    if a >= 0 or b < 0:
        return False
    fraction = a / (a - b)
    at = Point(before.x + fraction * (after.x - before.x), before.y + fraction * (after.y - before.y))
    return 0 <= line.projection(at) <= 1
