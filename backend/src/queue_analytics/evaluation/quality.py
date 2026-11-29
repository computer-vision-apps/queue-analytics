"""Approximate synthetic box matches, detector quality and track identity continuity."""

from dataclasses import dataclass, field

from queue_analytics.synthetic.scenes import SceneSpec
from queue_analytics.synthetic.truth import person_height
from queue_analytics.vision.tracker import iou
from queue_analytics.vision.types import Box

_MIN_VISIBLE_IOU = 0.30


def visible_boxes(scene: SceneSpec, index: int) -> dict[int, Box]:
    if scene.obstruction and scene.obstruction[0] <= index < scene.obstruction[1]:
        return {}
    result: dict[int, Box] = {}
    for actor in scene.actors:
        position = actor.position(index)
        if position is None:
            continue
        x, y = position[0] * scene.width, position[1] * scene.height
        height = person_height(position[1], scene.height)
        box = Box(max(0, x - height * 0.17), max(0, y - height), min(scene.width, x + height * 0.17), y)
        if box.width > height * 0.17:
            result[actor.actor_id] = box
    return result


def _assign(truth: dict[int, Box], boxes: list[Box]) -> dict[int, int]:
    pairs = sorted((-iou(ref, box), key, index) for key, ref in truth.items() for index, box in enumerate(boxes))
    matches: dict[int, int] = {}
    used: set[int] = set()
    for distance, key, index in pairs:
        if -distance < _MIN_VISIBLE_IOU:
            break
        if key not in matches and index not in used:
            matches[key] = index
            used.add(index)
    return matches


@dataclass(slots=True)
class Quality:
    true_positive: int = 0
    extra: int = 0
    missed: int = 0
    id_switches: int = 0
    fragments: int = 0
    _last_id: dict[int, int] = field(default_factory=dict)
    _previous: set[int] = field(default_factory=set)

    def accept(self, truth: dict[int, Box], detections: list[Box], tracks: dict[int, Box]) -> None:
        match = _assign(truth, detections)
        self.true_positive += len(match)
        self.extra += len(detections) - len(match)
        self.missed += len(truth) - len(match)
        track_ids = list(tracks)
        assignments = _assign(truth, list(tracks.values()))
        for key, index in assignments.items():
            current = track_ids[index]
            previous = self._last_id.get(key)
            if previous is not None:
                self.id_switches += int(previous != current)
                self.fragments += int(key not in self._previous)
            self._last_id[key] = current
        self._previous = set(assignments)

    def metrics(self) -> dict[str, int | float | None]:
        p, r = self.true_positive + self.extra, self.true_positive + self.missed
        return {
            "precisionAtIou30": self.true_positive / p if p else None,
            "recallAtIou30": self.true_positive / r if r else None,
            "detectorMatched": self.true_positive,
            "detectorExtra": self.extra,
            "detectorMissed": self.missed,
            "idSwitches": self.id_switches,
            "trackFragments": self.fragments,
        }
