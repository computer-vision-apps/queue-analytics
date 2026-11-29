"""Ground truth follows authored foot coordinates, not inferred boxes or the queue engine."""

from dataclasses import asdict, dataclass

from queue_analytics.synthetic.scenes import Actor, SceneSpec


@dataclass(frozen=True, slots=True)
class Label:
    actor: int
    frame: int
    outcome: str
    dwell: float | None = None


def person_height(y: float, frame_height: int) -> float:
    return frame_height * (0.27 + 0.23 * y)


_QUEUE_LEFT, _QUEUE_RIGHT = 0.24, 0.80
_QUEUE_TOP, _QUEUE_BOTTOM = 0.53, 0.92
_SERVICE_TOP, _SERVICE_BOTTOM = 0.52, 0.93


def _inside(x: float, y: float) -> bool:
    return _QUEUE_LEFT < x < _QUEUE_RIGHT and _QUEUE_TOP < y < _QUEUE_BOTTOM


def _actor_labels(actor: Actor, scene: SceneSpec) -> tuple[list[Label], list[int]]:
    lengths = [0] * scene.frames
    events: list[Label] = []
    inside = False
    entered: int | None = None
    previous = actor.position(0)
    for frame in range(scene.frames):
        position = actor.position(frame)
        now_inside = position is not None and _inside(*position)
        if now_inside and not inside and frame > 0:
            events.append(Label(actor.actor_id, frame, "ENTERED_QUEUE"))
            entered = frame
        if inside and not now_inside:
            events.append(_departure(actor, scene, frame, position, previous=previous, entered=entered))
            entered = None
        lengths[frame] = int(now_inside)
        inside, previous = now_inside, position
    if inside:
        events.append(Label(actor.actor_id, scene.frames - 1, "LOST"))
    return events, lengths


def _departure(
    actor: Actor,
    scene: SceneSpec,
    frame: int,
    position: tuple[float, float] | None,
    *,
    previous: tuple[float, float] | None,
    entered: int | None,
) -> Label:
    if position is None:
        return Label(actor.actor_id, frame, "LOST")
    x, y = position
    reaches = previous is not None and previous[0] < _QUEUE_RIGHT <= x and _SERVICE_TOP <= y <= _SERVICE_BOTTOM
    dwell = (frame - entered) / scene.fps if reaches and entered is not None else None
    return Label(actor.actor_id, frame, "REACHED_SERVICE" if reaches else "LEFT_UNSERVED", dwell)


def labels(scene: SceneSpec) -> tuple[list[Label], list[int]]:
    tracks = [_actor_labels(a, scene) for a in scene.actors]
    events = sorted((e for track, _ in tracks for e in track), key=lambda e: (e.frame, e.actor, e.outcome))
    return events, [sum(track[1][i] for track in tracks) for i in range(scene.frames)]


def truth(scene: SceneSpec) -> dict[str, object]:
    events, lengths = labels(scene)
    return {"schemaVersion": 1, "fps": scene.fps, "events": [asdict(e) for e in events], "queueLength": lengths}
