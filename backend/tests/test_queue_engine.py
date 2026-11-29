"""Deterministic queue journeys, with no dependency on a detector."""

import pytest

from queue_analytics.domain.engine import Frame, Observation, Outcome, QueueEngine, QueueRules, Transition
from queue_analytics.domain.geometry import EntrySide, OrientedLine, Point
from queue_analytics.domain.summary import observed_dwell

ROI = (Point(0.2, 0.2), Point(0.8, 0.2), Point(0.8, 0.8), Point(0.2, 0.8))
LINE = OrientedLine(Point(0.8, 0.35), Point(0.8, 0.65), EntrySide.LEFT)


def engine(line: OrientedLine = LINE) -> QueueEngine:
    return QueueEngine(QueueRules(ROI, line))


def frame(index: int, *tracks: tuple[int, float, float]) -> Frame:
    return Frame(index, index / 10, tuple(Observation(track, Point(x, y), 0.8) for track, x, y in tracks))


def move(queue: QueueEngine, positions: list[tuple[float, float]]) -> list[Transition]:
    return [event for index, (x, y) in enumerate(positions) for event in queue.accept(frame(index, (1, x, y))).events]


# Scenario [MEM-01] (docs/test-scenarios.md)
def test_edge_brushing_and_walk_past_never_join() -> None:
    events = move(engine(), [(x, 0.5) for x in (0.15, 0.21, 0.19, 0.25, 0.16, 0.21, 0.18)])
    assert events == []


# Scenario [MEM-02] [LEN-01] (docs/test-scenarios.md)
def test_standing_for_minutes_then_shuffling_keeps_both_members() -> None:
    queue = engine()
    samples = [
        queue.accept(frame(i, (1, 0.15 if i == 0 else 0.3, 0.5), (2, 0.5 if i < 1200 else 0.6, 0.55)))
        for i in range(1801)
    ]
    assert [(event.track, event.outcome) for sample in samples for event in sample.events] == [
        (1, Outcome.ENTERED_QUEUE)
    ]
    assert all(sample.length == 2 for sample in samples[2:])


# Scenario [MEM-02] (docs/test-scenarios.md)
def test_join_then_immediate_side_exit_has_one_of_each() -> None:
    events = move(engine(), [(0.1, 0.5), (0.3, 0.5), (0.31, 0.51), (0.1, 0.52), (0.09, 0.52)])
    assert [event.outcome for event in events] == [Outcome.ENTERED_QUEUE, Outcome.LEFT_UNSERVED]


# Scenario [MEM-03] [MEM-08] (docs/test-scenarios.md)
def test_till_at_end_is_evidence_and_finish_is_idempotent() -> None:
    queue = engine()
    events = move(queue, [(0.16, 0.5), (0.3, 0.5), (0.35, 0.5), (0.78, 0.5), (0.8, 0.5), (0.83, 0.5)])
    assert [event.outcome for event in events] == [Outcome.ENTERED_QUEUE, Outcome.REACHED_SERVICE]
    assert events[-1].dwell == pytest.approx(0.4)
    assert events[0].version < events[1].version
    assert queue.finish() == ()
    assert queue.finish() == ()
    assert queue.accept(frame(7, (1, 0.3, 0.5))).events == ()


# Scenario [MEM-04] (docs/test-scenarios.md)
@pytest.mark.parametrize(("line", "y"), [(LINE, 0.7), (OrientedLine(LINE.b, LINE.a, EntrySide.LEFT), 0.5)])
def test_off_span_or_wrong_direction_is_a_side_exit(line: OrientedLine, y: float) -> None:
    events = move(engine(line), [(x, y) for x in (0.17, 0.3, 0.4, 0.77, 0.86, 0.92)])
    assert [event.outcome for event in events] == [Outcome.ENTERED_QUEUE, Outcome.LEFT_UNSERVED]
    assert all(event.dwell is None for event in events)


# Scenario [MEM-05] (docs/test-scenarios.md)
def test_id_switch_inside_does_not_fabricate_join_or_service() -> None:
    queue = engine()
    move(queue, [(0.12, 0.5), (0.32, 0.5), (0.4, 0.5)])
    queue.accept(frame(3, (2, 0.4, 0.5)))
    queue.accept(frame(4, (2, 0.4, 0.5)))
    reading = queue.accept(frame(10, (2, 0.45, 0.5)))
    assert reading.length == 1
    assert [(event.track, event.outcome) for event in reading.events] == [(1, Outcome.LOST)]
    assert queue.finish()[0].track == 2


# Scenario [MEM-06] (docs/test-scenarios.md)
def test_duplicate_and_reordered_frames_make_no_changes() -> None:
    queue = engine()
    move(queue, [(0.12, 0.5), (0.3, 0.5), (0.32, 0.5)])
    for index in (2, 1, 0):
        reading = queue.accept(frame(index, (1, 0.9, 0.5)))
        assert reading.events == ()
        assert reading.length == 1


# Scenario [MEM-07] (docs/test-scenarios.md)
def test_short_gap_preserves_member_but_long_gap_cannot_be_service() -> None:
    queue = engine()
    move(queue, [(0.12, 0.5), (0.3, 0.5), (0.32, 0.5)])
    assert queue.accept(frame(4, (1, 0.76, 0.5))).length == 1
    reading = queue.accept(frame(15, (1, 0.9, 0.5)))
    assert reading.length == 0
    assert [event.outcome for event in reading.events] == [Outcome.LOST]


# Scenario [DWL-01] [MEM-08] (docs/test-scenarios.md)
def test_only_observed_completed_waits_enter_quantiles() -> None:
    queue = engine()
    readings = [
        queue.accept(frame(i, (1, x, 0.5), (2, x if i else 0.6, 0.55), (3, 0.4, 0.6)))
        for i, x in enumerate((0.1, 0.34, 0.38, 0.78, 0.88))
    ]
    events = [event for reading in readings for event in reading.events]
    events.extend(queue.finish())
    assert [event.outcome for event in events].count(Outcome.REACHED_SERVICE) == 2
    assert [event.outcome for event in events].count(Outcome.LOST) == 1
    assert observed_dwell(events).count == 1
    assert observed_dwell(events).p50 == pytest.approx(0.3)
    assert observed_dwell(events).p90 == pytest.approx(0.3)
    assert observed_dwell(queue.finish()).p90 is None
