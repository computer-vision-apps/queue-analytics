"""Queue geometry acceptance and boundary tests."""

import pytest

from queue_analytics.domain.geometry import EntrySide, OrientedLine, Point
from queue_analytics.domain.region import GeometryError, region_side, validate_polygon, validate_service


# Scenario [CFG-01] (docs/test-scenarios.md)
def test_concave_region_classifies_interior_notch_and_boundary() -> None:
    polygon = tuple(Point(x, y) for x, y in [(0.2, 0.2), (0.8, 0.2), (0.5, 0.5), (0.8, 0.8), (0.2, 0.8)])
    validate_polygon(polygon)
    assert region_side(polygon, Point(0.3, 0.5), 0.01) == 1
    assert region_side(polygon, Point(0.7, 0.5), 0.01) == -1
    assert region_side(polygon, Point(0.2, 0.6), 0.01) == 0


# Scenario [CFG-02] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    "coords",
    [
        [(0.1, 0.1), (0.9, 0.9), (0.9, 0.2), (0.1, 0.9)],
        [(0.1, 0.1), (0.11, 0.11), (0.11, 0.1)],
        [(0.1, 0.1), (0.2, 0.2), (0.3, 0.3)],
        [(0.1, 0.1), (0.9, 0.1), (0.1, 0.1), (0.4, 0.9)],
        [(0.1, 0.1), (1.01, 0.1), (0.4, 0.9)],
        [(float("nan"), 0.1), (0.9, 0.1), (0.4, 0.9)],
        [(0.1, 0.1), (0.9, 0.1)],
        [(0.1, 0.1)] * 17,
        [(0.1, 0.1), (0.9, 0.1), (0.6, 0.1), (0.9, 0.9), (0.1, 0.9)],
    ],
)
def test_invalid_polygon_is_refused(coords: list[tuple[float, float]]) -> None:
    with pytest.raises(GeometryError, match="polygon"):
        validate_polygon(tuple(Point(x, y) for x, y in coords))


# Scenario [CFG-03] (docs/test-scenarios.md)
@pytest.mark.parametrize("end", [Point(1.1, 0.8), Point(0.8, 0.23)])
def test_invalid_till_line_is_refused(end: Point) -> None:
    with pytest.raises(GeometryError, match="service line"):
        validate_service(OrientedLine(Point(0.8, 0.2), end, EntrySide.RIGHT))
