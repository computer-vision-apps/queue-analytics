"""Summarize completed observed dwell samples using linear interpolation."""

from collections.abc import Iterable
from dataclasses import dataclass

from queue_analytics.domain.engine import Outcome, Transition

_MIN_ARRIVAL_PER_MIN = 0.5
_MIN_FLOW_EVENTS = 2


@dataclass(frozen=True, slots=True)
class Dwell:
    count: int
    p50: float | None
    p90: float | None


@dataclass(frozen=True, slots=True)
class WaitEstimate:
    wait_seconds: float | None
    arrival_rate_per_minute: float | None
    window_seconds: float
    reason: str | None


@dataclass(frozen=True, slots=True)
class WaitHistory:
    joins: Iterable[float]
    till_arrivals: Iterable[float] | None = None
    observed_since: float = 0.0


def estimate_wait(
    freshness: str,
    queue_length: int | None,
    media_seconds: float | None,
    join_times: Iterable[float],
    *,
    window_seconds: float = 60.0,
) -> WaitEstimate:
    """Legacy Little's law calculation for the retrospective benchmark."""
    return _wait(freshness, queue_length, media_seconds, WaitHistory(join_times), window_seconds=window_seconds)


def forecast_wait(
    freshness: str,
    queue_length: int | None,
    media_seconds: float | None,
    history: WaitHistory,
    *,
    window_seconds: float = 60.0,
) -> WaitEstimate:
    """Forecast from repeated, approximately balanced flow observed by the query time."""
    if history.till_arrivals is None:
        history = WaitHistory(history.joins, (), history.observed_since)
    return _wait(freshness, queue_length, media_seconds, history, window_seconds=window_seconds)


def _wait(
    freshness: str,
    queue_length: int | None,
    media_seconds: float | None,
    history: WaitHistory,
    *,
    window_seconds: float,
) -> WaitEstimate:
    if freshness not in {"live", "final"} or queue_length is None or media_seconds is None:
        return WaitEstimate(None, None, window_seconds, "stale")
    start = max(history.observed_since, media_seconds - window_seconds)
    span = media_seconds - start
    if span <= 0.0:
        return WaitEstimate(None, 0.0, window_seconds, "insufficient_window")
    joins = sum(1 for t in history.joins if start <= t <= media_seconds)
    rate_per_min = (joins / span) * 60.0
    min_joins = 1 if history.till_arrivals is None else _MIN_FLOW_EVENTS
    if joins < min_joins or rate_per_min < _MIN_ARRIVAL_PER_MIN:
        return WaitEstimate(None, round(rate_per_min, 2), window_seconds, "low_arrival_rate")
    if history.till_arrivals is not None:
        tills = sum(1 for t in history.till_arrivals if start <= t <= media_seconds)
        if tills < _MIN_FLOW_EVENTS:
            return WaitEstimate(None, round(rate_per_min, 2), window_seconds, "low_till_throughput")
        if abs(joins - tills) > 1:
            return WaitEstimate(None, round(rate_per_min, 2), window_seconds, "unsteady_flow")
    wait_s = (queue_length / rate_per_min) * 60.0
    return WaitEstimate(round(wait_s, 1), round(rate_per_min, 2), window_seconds, None)


def _percentile(ordered: list[float], fraction: float) -> float:
    position = (len(ordered) - 1) * fraction
    before = int(position)
    after = min(before + 1, len(ordered) - 1)
    return ordered[before] + (position - before) * (ordered[after] - ordered[before])


def dwell_samples(seconds: Iterable[float]) -> Dwell:
    values = sorted(seconds)
    return Dwell(len(values), _percentile(values, 0.5), _percentile(values, 0.9)) if values else Dwell(0, None, None)


def observed_dwell(events: Iterable[Transition]) -> Dwell:
    return dwell_samples(e.dwell for e in events if e.outcome is Outcome.REACHED_SERVICE and e.dwell is not None)
