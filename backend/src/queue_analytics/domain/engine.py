"""Deterministic queue membership and directed service evidence from ordered frame observations."""

from dataclasses import dataclass
from enum import StrEnum

from queue_analytics.domain.geometry import OrientedLine, Point
from queue_analytics.domain.region import region_side, till_crossing, validate_polygon, validate_service

_TRANSITIONS_PER_FRAME = 4
_MAX_BAND = 0.05
_MAX_GAP_SECONDS = 5


class Outcome(StrEnum):
    ENTERED_QUEUE = "ENTERED_QUEUE"
    REACHED_SERVICE = "REACHED_SERVICE"
    LEFT_UNSERVED = "LEFT_UNSERVED"
    LOST = "LOST"


@dataclass(frozen=True, slots=True)
class QueueRules:
    polygon: tuple[Point, ...]
    service: OrientedLine
    band: float = 0.012
    stable_frames: int = 2
    max_gap: float = 0.65

    def __post_init__(self) -> None:
        validate_polygon(self.polygon)
        validate_service(self.service)
        if not 0 <= self.band < _MAX_BAND or self.stable_frames < 1 or not 0 < self.max_gap <= _MAX_GAP_SECONDS:
            raise ValueError("invalid queue observation rules")


@dataclass(frozen=True, slots=True)
class Observation:
    track: int
    foot: Point
    confidence: float


@dataclass(frozen=True, slots=True)
class Frame:
    index: int
    seconds: float
    observations: tuple[Observation, ...]
    usable: bool = True


@dataclass(frozen=True, slots=True)
class Transition:
    track: int
    outcome: Outcome
    version: int
    seconds: float
    confidence: float
    dwell: float | None = None


@dataclass(frozen=True, slots=True)
class Reading:
    length: int | None
    events: tuple[Transition, ...]
    confidence: float | None


@dataclass(slots=True)
class _Member:
    seen: float
    point: Point
    confidence: float
    inside: bool = False
    after_till: bool = False
    seen_outside: bool = False
    inside_streak: int = 0
    outside_streak: int = 0
    joined_at: float | None = None
    candidate_at: float | None = None
    on_approach: bool = False
    crossed: bool = False


class QueueEngine:
    def __init__(self, rules: QueueRules) -> None:
        self.rules = rules
        self._tracks: dict[int, _Member] = {}
        self._last: Frame | None = None
        self._last_reading = Reading(None, (), None)
        self._finished = False

    @staticmethod
    def _event(track: int, outcome: Outcome, frame: Frame, member: _Member) -> Transition:
        rank = tuple(Outcome).index(outcome)
        dwell = (
            frame.seconds - member.joined_at
            if outcome is Outcome.REACHED_SERVICE and member.joined_at is not None
            else None
        )
        return Transition(
            track, outcome, frame.index * _TRANSITIONS_PER_FRAME + rank, frame.seconds, member.confidence, dwell
        )

    def _expire(self, frame: Frame) -> list[Transition]:
        missing = [key for key, member in self._tracks.items() if frame.seconds - member.seen > self.rules.max_gap]
        events = []
        for key in missing:
            member = self._tracks.pop(key)
            if member.inside:
                events.append(self._event(key, Outcome.LOST, frame, member))
        return events

    def _service_crossed(self, member: _Member, point: Point) -> bool:
        line = self.rules.service
        side = line.signed_distance(point)
        if side < 0:
            member.crossed = False
        if side < -self.rules.band:
            member.on_approach = True
        if member.on_approach and till_crossing(line, member.point, point):
            member.crossed = True
        return member.crossed and side > self.rules.band

    @staticmethod
    def _streaks(member: _Member, side: int, frame: Frame) -> None:
        if side > 0 and member.inside_streak == 0:
            member.candidate_at = frame.seconds
        member.inside_streak = member.inside_streak + 1 if side > 0 else 0
        member.outside_streak = member.outside_streak + 1 if side < 0 else 0

    def _join(self, member: _Member) -> Outcome | None:
        if member.inside_streak < self.rules.stable_frames or member.after_till:
            return None
        member.inside = True
        member.crossed = False
        member.on_approach = self.rules.service.signed_distance(member.point) < -self.rules.band
        if not member.seen_outside:
            return None
        member.joined_at = member.candidate_at
        return Outcome.ENTERED_QUEUE

    def _update(self, member: _Member, observation: Observation, frame: Frame) -> Outcome | None:
        point = observation.foot
        crossed = member.inside and self._service_crossed(member, point)
        member.seen, member.point, member.confidence = frame.seconds, point, observation.confidence
        self._streaks(member, region_side(self.rules.polygon, point, self.rules.band), frame)
        if crossed:
            member.inside, member.after_till = False, True
            return Outcome.REACHED_SERVICE
        if member.outside_streak >= self.rules.stable_frames:
            was_inside = member.inside
            member.inside, member.seen_outside, member.after_till = False, True, False
            member.joined_at = None
            return Outcome.LEFT_UNSERVED if was_inside else None
        return None if member.inside else self._join(member)

    def _visit(self, observation: Observation, frame: Frame) -> Transition | None:
        member = self._tracks.get(observation.track)
        if member is None:
            member = _Member(frame.seconds, observation.foot, observation.confidence)
            member.seen_outside = region_side(self.rules.polygon, observation.foot, self.rules.band) < 0
            self._tracks[observation.track] = member
        outcome = self._update(member, observation, frame)
        return None if outcome is None else self._event(observation.track, outcome, frame, member)

    def accept(self, frame: Frame) -> Reading:
        if self._finished or (self._last and (frame.index <= self._last.index or frame.seconds <= self._last.seconds)):
            return Reading(self._last_reading.length, (), self._last_reading.confidence)
        self._last = Frame(frame.index, frame.seconds, (), frame.usable)
        events = self._expire(frame)
        if not frame.usable:
            self._last_reading = Reading(None, tuple(events), None)
            return self._last_reading
        seen: set[int] = set()
        for observation in frame.observations:
            if observation.track in seen:
                continue
            seen.add(observation.track)
            if (event := self._visit(observation, frame)) is not None:
                events.append(event)
        scores = [member.confidence for member in self._tracks.values() if member.inside]
        self._last_reading = Reading(len(scores), tuple(events), sum(scores) / len(scores) if scores else None)
        return self._last_reading

    def in_queue_ids(self) -> frozenset[int]:
        """Return currently active inside-queue track IDs for live ephemeral overlays."""
        return frozenset(track_id for track_id, member in self._tracks.items() if member.inside)

    def finish(self) -> tuple[Transition, ...]:
        self._finished = True
        if self._last is None:
            return ()
        events = tuple(
            self._event(key, Outcome.LOST, self._last, member) for key, member in self._tracks.items() if member.inside
        )
        self._tracks.clear()
        return events
