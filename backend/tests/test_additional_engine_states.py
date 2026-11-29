"""Unavailable frames and duplicate observations cannot invent joins."""

import pytest
from test_queue_engine import LINE, ROI, engine, frame

from queue_analytics.domain.engine import Frame, QueueRules


# Scenario [MEM-06] [MEM-08] (docs/test-scenarios.md)
def test_no_frames_no_departures_and_duplicate_track_does_not_count_twice() -> None:
    fresh = engine()
    assert fresh.finish() == ()
    queue = engine()
    queue.accept(frame(0, (1, .1, .5)))
    result = queue.accept(frame(1, (1, .4, .5), (1, .5, .5)))
    assert result.events == ()
    assert result.length == 0
    assert queue.accept(Frame(2, .2, (), False)).length is None
    with pytest.raises(ValueError, match="observation rules"):
        QueueRules(ROI, LINE, stable_frames=0)
