"""Practice test suite for `exercises/stubs.py`. Excluded from default pytest runs; run via `pytest -m exercise`."""

from __future__ import annotations

import pytest

from exercises.stubs import (
    kalman_predict_and_update,
    littles_law_wait,
    point_in_polygon_band,
    polygon_is_simple,
    queue_length_mae,
)

SQUARE = ((0.2, 0.3), (0.8, 0.3), (0.8, 0.8), (0.2, 0.8))


@pytest.mark.exercise
def test_exercise_point_in_polygon_band() -> None:
    assert point_in_polygon_band(SQUARE, (0.50, 0.50), band=0.012) == 1
    assert point_in_polygon_band(SQUARE, (0.10, 0.50), band=0.012) == -1
    assert point_in_polygon_band(SQUARE, (0.205, 0.50), band=0.012) == 0


@pytest.mark.exercise
def test_exercise_polygon_is_simple() -> None:
    assert polygon_is_simple(SQUARE) is True
    bowtie = ((0.2, 0.2), (0.8, 0.8), (0.8, 0.2), (0.2, 0.8))
    assert polygon_is_simple(bowtie) is False
    degenerate = ((0.1, 0.1), (0.5, 0.1))
    assert polygon_is_simple(degenerate) is False


@pytest.mark.exercise
def test_exercise_kalman_predict_and_update() -> None:
    mean = [100.0, 200.0, 0.5, 80.0, 4.0, 0.0, 0.0, 0.0]
    cov = [15.0, 15.0, 1.0, 15.0, 2.0, 2.0, 0.5, 2.0]
    post_mean, post_cov = kalman_predict_and_update(
        mean, cov, (110.0, 200.0, 0.5, 80.0), process_var=1.0, meas_var=4.0
    )
    assert post_mean[0] == pytest.approx(108.8, abs=1e-2)
    assert post_cov[0] == pytest.approx(3.2, abs=1e-2)


@pytest.mark.exercise
def test_exercise_littles_law_wait() -> None:
    wait = littles_law_wait(6, [15.0, 35.0, 55.0], now=60.0, window_seconds=60.0)
    assert wait == pytest.approx(120.0, abs=1e-3)
    assert littles_law_wait(6, [], now=60.0, window_seconds=60.0) is None
    assert littles_law_wait(None, [10.0, 20.0], now=60.0, window_seconds=60.0) is None
    assert littles_law_wait(3, [10.0, 30.0], now=25.0, window_seconds=60.0) is None


@pytest.mark.exercise
def test_exercise_queue_length_mae() -> None:
    pred = {0: 4, 1: None, 2: 5}
    truth = {0: 2, 1: 6, 2: 5}
    mae, usable, total = queue_length_mae(pred, truth)
    assert mae == pytest.approx(1.0)
    assert usable == 2
    assert total == 3
    assert queue_length_mae({0: None}, {0: 5}) == (None, 0, 1)


@pytest.mark.exercise
def test_exercise_debug_failure_investigation_notes_present() -> None:
    """Confirm the real-failure debugging prompt exists with data pointers."""
    from pathlib import Path

    prompt = Path(__file__).with_name("debug_occlusion_and_wait.md").read_text(encoding="utf-8")
    assert "minsk_queue_1" in prompt
    assert "MOT17-04-FRCNN" in prompt
    assert "real-results.json" in prompt
