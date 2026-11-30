"""A small SORT-style tracker: constant-velocity prediction with greedy IoU assignment.

IDs are ephemeral: they exist only for one stream and are not linked to any identity. Assignment is
greedy over a fully ordered score list, so a given detection sequence always yields the same IDs.
"""

import math
from dataclasses import dataclass
from typing import Protocol

from queue_analytics.vision.types import Box, Detection, Track


class Tracker(Protocol):
    @property
    def next_id(self) -> int: ...

    def seed_next_id(self, next_id: int) -> None: ...

    def reset(self) -> None: ...

    def update(self, detections: list[Detection]) -> list[Track]: ...


_VELOCITY_SMOOTHING = 0.5
# A distance-gated match must always rank below any genuine IoU match.
_DISTANCE_SCORE_SCALE = 0.01


@dataclass(frozen=True, slots=True)
class TrackerConfig:
    iou_threshold: float
    max_age: int
    min_hits: int
    distance_gate: float = 0.0  # maximum centre distance in box heights; 0 turns the fallback off

    def __post_init__(self) -> None:
        valid = (
            0.0 <= self.iou_threshold <= 1.0 and self.max_age >= 0 and self.min_hits >= 1 and self.distance_gate >= 0
        )
        if not valid:
            raise ValueError("invalid tracker configuration")


@dataclass(slots=True)
class _ActiveTrack:
    track_id: int
    box: Box
    confidence: float
    hits: int = 1
    missed: int = 0
    velocity_x: float = 0.0
    velocity_y: float = 0.0
    has_velocity: bool = False

    def predicted(self) -> Box:
        steps = self.missed + 1
        return self.box.shifted(self.velocity_x * steps, self.velocity_y * steps)

    def apply(self, detection: Detection) -> None:
        steps = self.missed + 1
        before, after = self.box.center, detection.box.center
        measured_x, measured_y = (after.x - before.x) / steps, (after.y - before.y) / steps
        keep = _VELOCITY_SMOOTHING if self.has_velocity else 0.0
        self.velocity_x = keep * self.velocity_x + (1 - keep) * measured_x
        self.velocity_y = keep * self.velocity_y + (1 - keep) * measured_y
        self.has_velocity = True
        self.box = detection.box
        self.confidence = detection.confidence
        self.hits += 1
        self.missed = 0


def iou(a: Box, b: Box) -> float:
    """Intersection over union: overlap area divided by combined area."""
    overlap = Box(max(a.x1, b.x1), max(a.y1, b.y1), min(a.x2, b.x2), min(a.y2, b.y2))
    if overlap.width <= 0 or overlap.height <= 0:
        return 0.0
    union = a.area + b.area - overlap.area
    return overlap.area / union if union > 0 else 0.0


class IouTracker:
    def __init__(self, config: TrackerConfig) -> None:
        self._config = config
        self._tracks: list[_ActiveTrack] = []
        self._next_id = 1

    @property
    def next_id(self) -> int:
        return self._next_id

    def seed_next_id(self, next_id: int) -> None:
        """After a process restart, continue above every ID already stored so IDs never collide."""
        self._next_id = max(self._next_id, next_id)

    def reset(self) -> None:
        """Invalidate all tracks. The ID counter keeps rising so an old ID can never be reissued."""
        self._tracks.clear()

    def update(self, detections: list[Detection]) -> list[Track]:
        matched_tracks, matched_detections = self._assign(detections)
        for track_index, detection_index in zip(matched_tracks, matched_detections, strict=True):
            self._tracks[track_index].apply(detections[detection_index])
        self._age_unmatched(set(matched_tracks))
        self._start_new(detections, set(matched_detections))
        return [
            Track(t.track_id, t.box, t.confidence, t.hits)
            for t in self._tracks
            if t.missed == 0 and t.hits >= self._config.min_hits
        ]

    def _score(self, predicted: Box, candidate: Box) -> float:
        overlap = iou(predicted, candidate)
        if overlap >= self._config.iou_threshold and overlap > 0:
            return overlap
        gate = self._config.distance_gate
        if gate <= 0 or predicted.height <= 0:
            return 0.0
        a, b = predicted.center, candidate.center
        distance = math.hypot(a.x - b.x, a.y - b.y) / predicted.height
        return _DISTANCE_SCORE_SCALE * (1 - distance / gate) if distance < gate else 0.0

    def _assign(self, detections: list[Detection]) -> tuple[list[int], list[int]]:
        pairs: list[tuple[float, int, int]] = []
        for track_index, track in enumerate(self._tracks):
            predicted = track.predicted()
            for detection_index, detection in enumerate(detections):
                score = self._score(predicted, detection.box)
                if score > 0:
                    pairs.append((-score, track_index, detection_index))
        pairs.sort()
        tracks: list[int] = []
        found: list[int] = []
        for _, track_index, detection_index in pairs:
            if track_index not in tracks and detection_index not in found:
                tracks.append(track_index)
                found.append(detection_index)
        return tracks, found

    def _age_unmatched(self, matched: set[int]) -> None:
        for index, track in enumerate(self._tracks):
            if index not in matched:
                track.missed += 1
        self._tracks = [track for track in self._tracks if track.missed <= self._config.max_age]

    def _start_new(self, detections: list[Detection], matched: set[int]) -> None:
        for index, detection in enumerate(detections):
            if index not in matched:
                self._tracks.append(_ActiveTrack(self._next_id, detection.box, detection.confidence))
                self._next_id += 1
