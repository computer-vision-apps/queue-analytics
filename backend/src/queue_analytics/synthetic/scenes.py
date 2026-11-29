"""Authored checkout paths. Clip splits are by scene, never by frame."""

from dataclasses import dataclass

from queue_analytics.domain.engine import QueueRules
from queue_analytics.domain.geometry import EntrySide, OrientedLine, Point

DOOR_A = Point(0.80, 0.52)
DOOR_B = Point(0.80, 0.93)
DEFAULT_RULES = QueueRules(
    (Point(0.24, 0.53), Point(0.80, 0.53), Point(0.80, 0.92), Point(0.24, 0.92)),
    OrientedLine(DOOR_A, DOOR_B, EntrySide.LEFT),
)
FPS = 12


@dataclass(frozen=True, slots=True)
class Waypoint:
    x: float
    y: float
    frame: int


@dataclass(frozen=True, slots=True)
class Actor:
    actor_id: int
    path: tuple[Waypoint, ...]
    palette: int

    def position(self, frame: int) -> tuple[float, float] | None:
        if not self.path[0].frame <= frame <= self.path[-1].frame:
            return None
        for start, end in zip(self.path, self.path[1:], strict=False):
            if start.frame <= frame <= end.frame:
                t = (frame - start.frame) / (end.frame - start.frame)
                return start.x + (end.x - start.x) * t, start.y + (end.y - start.y) * t
        return self.path[-1].x, self.path[-1].y


@dataclass(frozen=True, slots=True)
class SceneSpec:
    scene_id: str
    fps: int
    frames: int
    seed: int
    actors: tuple[Actor, ...]
    width: int = 640
    height: int = 360
    lighting: tuple[tuple[int, float], ...] = ((0, 1.0),)
    noise_sigma: float = 2.0
    blur_kernel: int = 0
    obstruction: tuple[int, int] | None = None
    conditions: tuple[str, ...] = ()
    split: str = "held-out"


def actor(number: int, *path: tuple[float, float, float]) -> Actor:
    return Actor(number, tuple(Waypoint(x, y, round(seconds * FPS)) for seconds, x, y in path), number * 17)


def checkout(number: int, start: float, leave: float, y: float) -> Actor:
    return actor(number, (start, 0.06, y), (start + 2, 0.52, y), (leave, 0.52, y), (leave + 3, 1.08, y))


def scenes() -> tuple[SceneSpec, ...]:
    return (
        SceneSpec(
            "orderly",
            FPS,
            180,
            101,
            (checkout(1, 1, 4, 0.74), checkout(2, 6, 10, 0.77)),
            split="tuning",
            conditions=("orderly",),
        ),
        SceneSpec(
            "stationary",
            FPS,
            564,
            138,
            (checkout(1, 1, 39, 0.75), checkout(2, 3, 42, 0.87)),
            split="tuning",
            conditions=("stationary",),
        ),
        SceneSpec(
            "side_exit",
            FPS,
            160,
            221,
            (actor(1, (1, 0.09, 0.75), (3, 0.45, 0.75), (7, 0.48, 0.74), (10, 0.50, 0.38)),),
            conditions=("side exit",),
        ),
        SceneSpec(
            "walk_past",
            FPS,
            150,
            246,
            (actor(1, (2, 0.22, 0.72), (2.1, 0.244, 0.72), (2.3, 0.16, 0.72), (5, 0.1, 0.50)),),
            conditions=("brief edge brush",),
        ),
        SceneSpec(
            "dense",
            FPS,
            192,
            304,
            (checkout(1, 1, 7, 0.77), checkout(2, 1.15, 7.15, 0.78), checkout(3, 3, 12, 0.86)),
            conditions=("overlap", "side by side"),
        ),
        SceneSpec(
            "dim_blur",
            FPS,
            180,
            423,
            (checkout(1, 1, 8, 0.74),),
            width=320,
            height=180,
            lighting=((0, 0.48),),
            blur_kernel=5,
            conditions=("dim", "low resolution"),
        ),
        SceneSpec("noise", FPS, 180, 540, (checkout(1, 1, 8, 0.74),), noise_sigma=20.0, conditions=("sensor noise",)),
        SceneSpec(
            "covered",
            FPS,
            180,
            603,
            (checkout(1, 1, 8, 0.74),),
            obstruction=(65, 101),
            conditions=("camera obstruction",),
        ),
        SceneSpec("empty", FPS, 96, 740, (), conditions=("empty",)),
        SceneSpec(
            "clip_boundary",
            FPS,
            120,
            808,
            (actor(1, (0, 0.44, 0.80), (2, 0.44, 0.80), (8, 0.54, 0.80), (9.92, 0.55, 0.80)),),
            conditions=("initial occupancy", "incomplete"),
        ),
        SceneSpec(
            "development_exposure",
            FPS,
            252,
            2711,
            (
                actor(1, (1, 0.08, 0.67), (3, 0.65, 0.67), (15, 0.65, 0.67), (18, 1.05, 0.67)),
                actor(2, (4, 0.07, 0.85), (6, 0.39, 0.85), (13, 0.39, 0.85)),
            ),
            lighting=((0, 1.0), (36, 1.0), (108, 0.58), (204, 1.22), (251, 1.0)),
            conditions=("gradual exposure drift", "stationary pair", "disappears before till"),
            split="development",
        ),
    )
