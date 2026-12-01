"""Starter exercise stubs. Implement each function cleanly so `pytest -m exercise` passes.

Do not import solutions from `queue_analytics` inside your implementations; implement the formulas directly from
first principles (`docs/learning.md`).
"""

from __future__ import annotations

from collections.abc import Sequence


def point_in_polygon_band(
    polygon: Sequence[tuple[float, float]],
    point: tuple[float, float],
    band: float = 0.012,
) -> int:
    """Return +1 inside beyond `band`, -1 outside beyond `band`, or 0 within `band` of any polygon edge."""
    raise NotImplementedError("Exercise 1: implement ray-casting and segment distance hysteresis band")


def polygon_is_simple(polygon: Sequence[tuple[float, float]]) -> bool:
    """Return True iff `polygon` has >= 3 vertices, non-zero area, and no non-adjacent self-intersections."""
    raise NotImplementedError("Exercise 2: implement orientation/segment intersection check for polygon validity")


def kalman_predict_and_update(
    mean: list[float],
    cov_diag: list[float],
    measurement: tuple[float, float, float, float],
    *,
    process_var: float = 1.0,
    meas_var: float = 4.0,
) -> tuple[list[float], list[float]]:
    """Run one constant-velocity prediction and diagonal Kalman update on `[cx, cy, a, h, vx, vy, va, vh]`."""
    raise NotImplementedError("Exercise 3: implement Kalman predict (dt=1) and measurement update")


def littles_law_wait(
    queue_length: int | None,
    join_times: Sequence[float],
    now: float,
    *,
    window_seconds: float = 60.0,
    min_rate_per_minute: float = 0.5,
) -> float | None:
    """Estimate `W = L / lambda` in seconds over the trailing window, returning None if gated out."""
    raise NotImplementedError("Exercise 4: implement rolling arrival rate lambda and W = L / lambda gate")


def queue_length_mae(
    predicted: dict[int, int | None],
    truth: dict[int, int],
) -> tuple[float | None, int, int]:
    """Return `(mae, usable_count, total_truth_seconds)` ignoring seconds where prediction is missing/None."""
    raise NotImplementedError("Exercise 5: compute usable-only queue length MAE without zero-filling gaps")
