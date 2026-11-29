"""Draws a scene frame: a store-front background and articulated, faceless figures."""

import itertools
import math
from typing import NamedTuple, cast

import cv2
import numpy as np

from queue_analytics.domain.geometry import Point
from queue_analytics.synthetic.scenes import DOOR_A, DOOR_B, Actor, SceneSpec
from queue_analytics.synthetic.truth import person_height
from queue_analytics.vision.types import Image

_SHIRTS = [(60, 76, 190), (170, 110, 50), (70, 150, 80), (40, 170, 210), (150, 80, 150), (210, 210, 215), (60, 60, 70)]
_TROUSERS = [(70, 50, 40), (60, 60, 60), (120, 100, 80), (40, 40, 100), (30, 30, 35)]
_SKIN = [(110, 140, 190), (90, 120, 165), (70, 95, 135), (55, 75, 105), (130, 165, 215)]
_HAIR = [(30, 30, 35), (35, 55, 85), (60, 70, 90), (140, 150, 160)]
_Pixel = tuple[int, int]
_Color = tuple[int, int, int]
_MOVING_EPSILON = 1e-5  # smaller than any authored step, so a standing actor does not swing its limbs


def _pt(x: float, y: float) -> _Pixel:
    return (round(x), round(y))


def _background(width: int, height: int, seed: int) -> Image:
    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    horizon = int(height * 0.40)
    door_x = int(width * 0.60)
    canvas[:horizon, :door_x] = (150, 142, 132)  # outside wall
    canvas[:horizon, door_x:] = (185, 192, 200)  # store interior wall
    for x in range(door_x + 30, width, max(width // 9, 8)):  # shelving on the store side
        cv2.rectangle(canvas, (x, int(height * 0.08)), (x + width // 14, horizon), (120, 130, 150), -1)
        cv2.rectangle(canvas, (x, int(height * 0.08)), (x + width // 14, horizon), (90, 95, 110), 1)
    floor = np.linspace(105, 165, height - horizon, dtype=np.float32)[:, None, None]
    canvas[horizon:] = np.clip(floor * np.array([1.0, 0.97, 0.92], np.float32), 0, 255).astype(np.uint8)
    for row in range(horizon, height, max(height // 12, 6)):  # floor tiles give motion a stable texture
        cv2.line(canvas, (0, row), (width, row), (95, 95, 92), 1)
    top = _pt(DOOR_A.x * width, DOOR_A.y * height)
    bottom = _pt(DOOR_B.x * width, DOOR_B.y * height)
    cv2.line(canvas, top, bottom, (70, 80, 88), max(width // 160, 2), cv2.LINE_AA)  # threshold strip
    rng = np.random.default_rng(seed)
    grain = rng.normal(0, 3.0, canvas.shape).astype(np.float32)
    return cast(Image, np.clip(canvas.astype(np.float32) + grain, 0, 255).astype(np.uint8))


def _limb(canvas: Image, joints: list[Point], color: tuple[int, int, int], thickness: int) -> None:
    for start, end in itertools.pairwise(joints):
        cv2.line(canvas, _pt(start.x, start.y), _pt(end.x, end.y), color, thickness, cv2.LINE_AA)


def _leg(hip: Point, swing: float, height: float) -> list[Point]:
    knee = Point(hip.x + math.sin(swing) * height * 0.24, hip.y + math.cos(swing) * height * 0.24)
    bend = swing - 0.5 * max(0.0, -math.sin(swing))
    foot = Point(knee.x + math.sin(bend) * height * 0.25, knee.y + math.cos(bend) * height * 0.25)
    return [hip, knee, foot]


def _arm(shoulder: Point, swing: float, height: float) -> list[Point]:
    elbow = Point(shoulder.x + math.sin(swing) * height * 0.16, shoulder.y + math.cos(swing) * height * 0.16)
    hand = Point(elbow.x + math.sin(swing * 1.4) * height * 0.15, elbow.y + math.cos(swing * 1.4) * height * 0.15)
    return [shoulder, elbow, hand]


class _Colors(NamedTuple):
    shirt: _Color
    trousers: _Color
    skin: _Color
    hair: _Color


def _colors(actor: Actor) -> _Colors:
    return _Colors(
        _SHIRTS[actor.palette % len(_SHIRTS)],
        _TROUSERS[(actor.palette // 7) % len(_TROUSERS)],
        _SKIN[(actor.palette // 3) % len(_SKIN)],
        _HAIR[(actor.palette // 5) % len(_HAIR)],
    )


def _shade(color: _Color, factor: float) -> _Color:
    return (int(color[0] * factor), int(color[1] * factor), int(color[2] * factor))


def _draw_body(canvas: Image, foot: Point, height: float, swing: float, *, colors: _Colors) -> None:
    """Shadow, then back leg and arm, front leg, torso and front arm: the order matters for overlap."""
    x, y = foot.x, foot.y
    hip = Point(x, y - height * 0.50)
    shoulder = Point(x, y - height * 0.80)
    limb = max(int(height * 0.075), 2)
    cv2.ellipse(canvas, _pt(x, y), (int(height * 0.2), max(int(height * 0.04), 1)), 0, 0, 360, (70, 70, 72), -1)
    _limb(canvas, _leg(hip, -swing, height), _shade(colors.trousers, 0.72), limb)
    _limb(canvas, _arm(shoulder, swing, height), _shade(colors.shirt, 0.7), limb)
    _limb(canvas, _leg(hip, swing, height), colors.trousers, limb)
    half = height * 0.105
    torso = np.array(
        [_pt(x - half, shoulder.y), _pt(x + half, shoulder.y), _pt(x + half * 0.85, hip.y), _pt(x - half * 0.85, hip.y)]
    )
    cv2.fillConvexPoly(canvas, torso, colors.shirt, cv2.LINE_AA)
    _limb(canvas, _arm(shoulder, -swing, height), colors.shirt, limb)


def _draw_head(canvas: Image, foot: Point, height: float, colors: _Colors) -> None:
    head = _pt(foot.x, foot.y - height * 0.90)
    radius = max(int(height * 0.085), 2)
    cv2.circle(canvas, head, radius, colors.skin, -1, cv2.LINE_AA)
    cv2.ellipse(canvas, head, (radius, radius), 0, 180, 360, colors.hair, -1, cv2.LINE_AA)  # hair only, no face


def _draw_person(canvas: Image, actor: Actor, frame: int, scene: SceneSpec) -> None:
    position = actor.position(frame)
    if position is None:
        return
    foot = Point(position[0] * scene.width, position[1] * scene.height)
    height = person_height(position[1], scene.height)
    previous = actor.position(max(frame - 1, actor.path[0].frame)) or position
    moving = abs(position[0] - previous[0]) + abs(position[1] - previous[1]) > _MOVING_EPSILON
    swing = math.sin(frame * 0.75 + actor.actor_id) * 0.5 if moving else 0.04
    colors = _colors(actor)
    _draw_body(canvas, foot, height, swing, colors=colors)
    _draw_head(canvas, foot, height, colors)


class SceneRenderer:
    def __init__(self, scene: SceneSpec) -> None:
        self.scene = scene
        self.background = _background(scene.width, scene.height, scene.seed)

    def _gain(self, frame: int) -> float:
        points = self.scene.lighting
        xs = [float(point[0]) for point in points]
        ys = [point[1] for point in points]
        return float(np.interp(frame, xs, ys))

    def frame(self, frame: int) -> Image:
        scene = self.scene
        canvas = self.background.copy()
        drawn = [a for a in scene.actors if a.position(frame) is not None]
        for actor in sorted(drawn, key=lambda a: (a.position(frame) or (0.0, 0.0))[1]):
            _draw_person(canvas, actor, frame, scene)
        if scene.obstruction is not None and scene.obstruction[0] <= frame < scene.obstruction[1]:
            canvas[:] = (10, 10, 12)
        if scene.blur_kernel:
            canvas = cast(Image, cv2.GaussianBlur(canvas, (scene.blur_kernel, scene.blur_kernel), 0))
        rng = np.random.default_rng(scene.seed * 100_000 + frame)
        noise = rng.normal(0, scene.noise_sigma, canvas.shape).astype(np.float32)
        lit = canvas.astype(np.float32) * self._gain(frame) + noise
        return cast(Image, np.clip(lit, 0, 255).astype(np.uint8))
