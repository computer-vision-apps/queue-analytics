"""The IoU tracker keeps short-lived IDs stable across frames and across brief detection gaps."""

import pytest

from queue_analytics.vision.byte_tracker import ByteTracker
from queue_analytics.vision.pipeline import detection_confidence, tracker_for
from queue_analytics.vision.sort_tracker import SortTracker, hungarian_assign, state_to_box
from queue_analytics.vision.tracker import IouTracker, TrackerConfig, iou
from queue_analytics.vision.types import Box, Detection


def det(x1: float, y1: float, width: float = 40, height: float = 100, confidence: float = 0.9) -> Detection:
    return Detection(Box(x1, y1, x1 + width, y1 + height), confidence)


CONFIG = TrackerConfig(iou_threshold=0.2, max_age=3, min_hits=2, distance_gate=0.0)


def test_iou_of_identical_boxes_is_one() -> None:
    box = Box(0, 0, 10, 10)
    assert iou(box, box) == pytest.approx(1.0)


def test_iou_of_disjoint_boxes_is_zero() -> None:
    assert iou(Box(0, 0, 10, 10), Box(20, 20, 30, 30)) == pytest.approx(0.0)


def test_iou_of_half_overlapping_boxes() -> None:
    assert iou(Box(0, 0, 10, 10), Box(5, 0, 15, 10)) == pytest.approx(50 / 150)


def test_iou_of_a_zero_area_box_is_zero() -> None:
    assert iou(Box(0, 0, 0, 0), Box(0, 0, 0, 0)) == pytest.approx(0.0)


def test_track_is_not_reported_until_it_has_min_hits() -> None:
    tracker = IouTracker(CONFIG)
    assert tracker.update([det(0, 0)]) == []
    assert len(tracker.update([det(2, 0)])) == 1


def test_a_moving_detection_keeps_its_id() -> None:
    tracker = IouTracker(CONFIG)
    ids = set()
    for step in range(8):
        for track in tracker.update([det(step * 6, 0)]):
            ids.add(track.track_id)
    assert ids == {1}


def test_two_separate_people_get_different_ids() -> None:
    tracker = IouTracker(CONFIG)
    tracker.update([det(0, 0), det(300, 0)])
    tracks = tracker.update([det(2, 0), det(302, 0)])
    assert sorted(track.track_id for track in tracks) == [1, 2]


def test_id_survives_a_gap_shorter_than_max_age() -> None:
    tracker = IouTracker(CONFIG)
    tracker.update([det(0, 0)])
    (before,) = tracker.update([det(4, 0)])
    tracker.update([])
    tracker.update([])
    (after,) = tracker.update([det(16, 0)])
    assert after.track_id == before.track_id


def test_track_is_dropped_after_max_age() -> None:
    tracker = IouTracker(CONFIG)
    tracker.update([det(0, 0)])
    tracker.update([det(2, 0)])
    for _ in range(5):
        tracker.update([])
    tracker.update([det(2, 0)])
    (track,) = tracker.update([det(2, 0)])
    assert track.track_id == 2


def test_unmatched_tracks_are_not_reported_in_a_gap_frame() -> None:
    tracker = IouTracker(CONFIG)
    tracker.update([det(0, 0)])
    tracker.update([det(2, 0)])
    assert tracker.update([]) == []


def test_velocity_prediction_follows_fast_motion_that_plain_iou_would_lose() -> None:
    tracker = IouTracker(CONFIG)
    ids = []
    # After the first slow step each jump overlaps by under the IoU threshold unless velocity is predicted.
    for x in [0, 15, 45, 75, 105, 135]:
        for track in tracker.update([det(x, 0)]):
            ids.append(track.track_id)
    assert set(ids) == {1}


def test_distance_gate_recovers_a_match_with_no_overlap() -> None:
    config = TrackerConfig(iou_threshold=0.2, max_age=3, min_hits=1, distance_gate=2.0)
    tracker = IouTracker(config)
    (first,) = tracker.update([det(0, 0)])
    (second,) = tracker.update([det(60, 0)])
    assert second.track_id == first.track_id


def test_distance_gate_off_starts_a_new_track_for_no_overlap() -> None:
    config = TrackerConfig(iou_threshold=0.2, max_age=3, min_hits=1, distance_gate=0.0)
    tracker = IouTracker(config)
    tracker.update([det(0, 0)])
    (second,) = tracker.update([det(200, 0)])
    assert second.track_id == 2


def test_reset_invalidates_ids_but_does_not_reuse_them() -> None:
    tracker = IouTracker(CONFIG)
    tracker.update([det(0, 0)])
    tracker.reset()
    tracker.update([det(0, 0)])
    (track,) = tracker.update([det(2, 0)])
    assert track.track_id == 2


def test_seeding_the_id_counter_only_moves_it_forward() -> None:
    tracker = IouTracker(CONFIG)
    tracker.seed_next_id(50)
    tracker.seed_next_id(10)
    tracker.update([det(0, 0)])
    (track,) = tracker.update([det(2, 0)])
    assert track.track_id == 50
    assert tracker.next_id == 51


def test_tracker_is_deterministic() -> None:
    frames = [[det(i * 5, 0), det(300 - i * 5, 0)] for i in range(10)]

    def ids() -> list[list[int]]:
        tracker = IouTracker(CONFIG)
        return [[t.track_id for t in tracker.update(frame)] for frame in frames]

    assert ids() == ids()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"iou_threshold": 1.5, "max_age": 3, "min_hits": 2, "distance_gate": 0.0},
        {"iou_threshold": 0.2, "max_age": -1, "min_hits": 2, "distance_gate": 0.0},
        {"iou_threshold": 0.2, "max_age": 3, "min_hits": 0, "distance_gate": 0.0},
        {"iou_threshold": 0.2, "max_age": 3, "min_hits": 2, "distance_gate": -1.0},
    ],
)
def test_invalid_config_is_rejected(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="invalid"):
        TrackerConfig(**kwargs)  # type: ignore[arg-type]


def test_sort_tracker_maintains_id_across_occlusion_and_seeds() -> None:
    tracker = SortTracker(TrackerConfig(iou_threshold=0.2, max_age=5, min_hits=2))
    tracker.seed_next_id(10)
    assert tracker.update([det(10, 20), det(200, 20)]) == []
    tracks = tracker.update([det(15, 20), det(205, 20)])
    assert [t.track_id for t in tracks] == [10, 11]
    assert tracker.next_id == 12
    # Brief missing detection keeps track predicted via Kalman filter.
    missing_step = tracker.update([det(210, 20)])
    assert [t.track_id for t in missing_step] == [11]
    assert missing_step[0].hits == 3
    assert missing_step[0].box.x1 == pytest.approx(210, abs=0.5)
    recovered = tracker.update([det(25, 20), det(215, 20)])
    assert [t.track_id for t in recovered] == [10, 11]
    tracker.reset()
    assert tracker.update([det(25, 20)]) == []


def test_bytetrack_recovers_low_confidence_without_spawning_noise() -> None:
    tracker = ByteTracker(
        TrackerConfig(iou_threshold=0.2, max_age=6, min_hits=2),
        high_threshold=0.5,
        low_threshold=0.1,
        second_iou_threshold=0.25,
    )
    tracker.seed_next_id(5)
    assert tracker.update([det(0, 0, confidence=0.8), det(300, 0, confidence=0.15)]) == []
    tracks = tracker.update([det(4, 0, confidence=0.8), det(300, 0, confidence=0.15)])
    assert [t.track_id for t in tracks] == [5]
    # Confirmed track dips to low confidence on frame 3 and is recovered without changing ID.
    low_recovery = tracker.update([det(8, 0, confidence=0.18)])
    assert len(low_recovery) == 1
    assert low_recovery[0].track_id == 5
    # Returning to high confidence stays on ID 5.
    back = tracker.update([det(12, 0, confidence=0.85)])
    assert [t.track_id for t in back] == [5]
    assert tracker.next_id == 6
    tracker.reset()
    with pytest.raises(ValueError, match="invalid ByteTracker"):
        ByteTracker(high_threshold=0.2, low_threshold=0.5)


def test_sort_and_pipeline_tracker_edge_cases() -> None:
    assert isinstance(tracker_for("greedy"), IouTracker)
    assert isinstance(tracker_for("sort"), SortTracker)
    assert isinstance(tracker_for("bytetrack"), ByteTracker)
    assert detection_confidence(0.4, "bytetrack") == pytest.approx(0.1)
    assert detection_confidence(0.4, "sort") == pytest.approx(0.4)
    with pytest.raises(ValueError, match="unknown tracker"):
        tracker_for("missing")

    # Clamping prevents negative size/aspect when Kalman velocities drift negative during misses.
    import numpy as np

    clamped = state_to_box(np.array([[50.0], [50.0], [-1.0], [-5.0], [0.0], [0.0], [0.0], [0.0]]))
    assert clamped.height == pytest.approx(1.0)
    assert clamped.width == pytest.approx(0.05)
    assert hungarian_assign([], [], 0.2) == ([], [], [])

    sort = SortTracker()
    for _ in range(3):
        sort.update([det(100, 100, width=20, height=40)])
    # Shrinking detection injects negative velocity, exercising velocity clamp on predict during gaps.
    sort.update([det(100, 100, width=2, height=4)])
    for _ in range(10):
        sort.update([])
    assert sort.update([]) == []
