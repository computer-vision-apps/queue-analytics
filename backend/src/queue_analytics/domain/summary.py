"""Summarize completed observed dwell samples using linear interpolation."""

from collections.abc import Iterable
from dataclasses import dataclass

from queue_analytics.domain.engine import Outcome, Transition


@dataclass(frozen=True, slots=True)
class Dwell:
    count: int
    p50: float | None
    p90: float | None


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
