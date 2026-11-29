"""Signed-side geometry: which side of an oriented doorway line a point is on."""

import math

import pytest

from queue_analytics.domain.geometry import EntrySide, LineError, OrientedLine, Point, Zone, validate_normalized_line


def horizontal(entry_side: EntrySide = EntrySide.RIGHT) -> OrientedLine:
    # In image coordinates y grows downward, so walking +x has its right-hand side at larger y.
    return OrientedLine(Point(0, 100), Point(200, 100), entry_side)


def test_point_on_the_right_of_travel_is_positive_when_entry_side_is_right() -> None:
    assert horizontal().signed_distance(Point(50, 130)) == pytest.approx(30)


def test_point_on_the_left_of_travel_is_negative_when_entry_side_is_right() -> None:
    assert horizontal().signed_distance(Point(50, 70)) == pytest.approx(-30)


def test_reversing_the_entry_side_flips_the_sign() -> None:
    assert horizontal(EntrySide.LEFT).signed_distance(Point(50, 130)) == pytest.approx(-30)


def test_signed_distance_is_in_pixels_for_a_diagonal_line() -> None:
    line = OrientedLine(Point(0, 0), Point(100, 100), EntrySide.RIGHT)
    assert abs(line.signed_distance(Point(100, 0))) == pytest.approx(70.7106, rel=1e-3)


@pytest.mark.parametrize(
    ("point", "zone"),
    [
        (Point(100, 130), Zone.INSIDE),
        (Point(100, 70), Zone.OUTSIDE),
        (Point(100, 105), Zone.BAND),
        (Point(100, 95), Zone.BAND),
    ],
)
def test_classify_uses_disjoint_bands(point: Point, zone: Zone) -> None:
    assert horizontal().classify(point, band=10, span_margin=0.0) is zone


def test_exact_band_edge_is_stable_not_band() -> None:
    assert horizontal().classify(Point(100, 110), band=10, span_margin=0.0) is Zone.INSIDE


def test_point_past_the_end_of_the_door_is_off_span() -> None:
    assert horizontal().classify(Point(260, 130), band=10, span_margin=0.1) is Zone.OFF_SPAN


def test_span_margin_extends_the_door_slightly() -> None:
    assert horizontal().classify(Point(210, 130), band=10, span_margin=0.1) is Zone.INSIDE


@pytest.mark.parametrize("entry_side", [EntrySide.LEFT, EntrySide.RIGHT])
@pytest.mark.parametrize(
    ("a", "b"), [(Point(0, 100), Point(200, 100)), (Point(240, 80), Point(120, 280)), (Point(50, 300), Point(60, 20))]
)
def test_inward_normal_is_a_unit_vector_pointing_at_the_inside(a: Point, b: Point, entry_side: EntrySide) -> None:
    line = OrientedLine(a, b, entry_side)
    nx, ny = line.inward_normal()
    assert math.hypot(nx, ny) == pytest.approx(1.0)
    middle = Point((a.x + b.x) / 2, (a.y + b.y) / 2)
    assert line.signed_distance(Point(middle.x + nx * 25, middle.y + ny * 25)) == pytest.approx(25)
    assert line.signed_distance(Point(middle.x - nx * 25, middle.y - ny * 25)) == pytest.approx(-25)


def test_zero_length_line_is_rejected_at_construction() -> None:
    with pytest.raises(LineError, match="distinct"):
        OrientedLine(Point(5, 5), Point(5, 5), EntrySide.RIGHT)


def test_normalized_line_scales_to_pixels_with_frame_aspect() -> None:
    line = OrientedLine.from_normalized(Point(0.0, 0.5), Point(1.0, 0.5), EntrySide.RIGHT, (640, 360))
    assert line.a == Point(0, 180)
    assert line.b == Point(640, 180)


@pytest.mark.parametrize(
    ("a", "b", "message"),
    [
        (Point(-0.1, 0.5), Point(1.0, 0.5), "inside the frame"),
        (Point(0.0, 0.5), Point(1.2, 0.5), "inside the frame"),
        (Point(0.5, 0.5), Point(0.5, 0.5), "distinct"),
        (Point(0.5, 0.5), Point(0.51, 0.5), "too short"),
    ],
)
def test_validate_normalized_line_rejects(a: Point, b: Point, message: str) -> None:
    with pytest.raises(LineError, match=message):
        validate_normalized_line(a, b)


def test_validate_normalized_line_accepts_a_real_door() -> None:
    validate_normalized_line(Point(0.2, 0.5), Point(0.8, 0.5))
