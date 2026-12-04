"""Syntetyczne sylwetki do testów detektora zamachów (bez kamery)."""

from __future__ import annotations

import math
import random

ASPECT = 4.0 / 3.0
TORSO = 0.30          # długość tułowia w jednostkach skorygowanych (Y obrazu)
HALF_SHOULDER = 0.11  # połowa szerokości barków


def body_points(
    wrist_uv: tuple[float, float],
    elbow_uv: tuple[float, float],
    hand: str = "prawa",
    center: tuple[float, float] = (0.5 * ASPECT, 0.40),
    lean: float = 0.0,
    shake: tuple[float, float] = (0.0, 0.0),
    noise: float = 0.0,
    rng: random.Random | None = None,
    visibility: float = 0.95,
    wrist_visibility: float | None = None,
):
    """Buduje punkty osoby zwróconej do kamery w widoku lustrzanym.

    ``wrist_uv`` i ``elbow_uv`` są podane w jednostkach tułowia względem
    środka barków: u > 0 to strona ręki dominującej, v > 0 to dół obrazu.
    ``lean`` przesuwa całą górną część ciała w bok (przechylenie tułowia).
    """
    rng = rng or random.Random(1)
    axis = 1.0 if hand == "prawa" else -1.0
    cx, cy = center
    sx = cx + lean * TORSO + shake[0]
    sy = cy + shake[1]
    hip_x = cx + shake[0]
    hip_y = cy + TORSO + shake[1]
    dom = "right" if hand == "prawa" else "left"
    other = "left" if dom == "right" else "right"
    pts = {
        f"{dom}_shoulder": (sx + axis * HALF_SHOULDER, sy),
        f"{other}_shoulder": (sx - axis * HALF_SHOULDER, sy),
        f"{dom}_hip": (hip_x + axis * 0.08, hip_y),
        f"{other}_hip": (hip_x - axis * 0.08, hip_y),
        f"{dom}_elbow": (sx + axis * elbow_uv[0] * TORSO, sy + elbow_uv[1] * TORSO),
        f"{dom}_wrist": (sx + axis * wrist_uv[0] * TORSO, sy + wrist_uv[1] * TORSO),
        f"{other}_elbow": (sx - axis * 0.25 * TORSO, sy + 0.55 * TORSO),
        f"{other}_wrist": (sx - axis * 0.15 * TORSO, sy + 0.95 * TORSO),
        "nose": (sx, sy - 0.45 * TORSO),
    }
    result = {}
    for name, (x, y) in pts.items():
        x += rng.gauss(0, noise) if noise else 0.0
        y += rng.gauss(0, noise) if noise else 0.0
        result[name] = (x / ASPECT, y)
    vis = {name: visibility for name in result}
    if wrist_visibility is not None:
        vis[f"{dom}_wrist"] = wrist_visibility
    return result, vis


def lerp(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def ease(t: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, t)))


class Sequence:
    """Generator klatek 30 fps z zapisem stanów detektora."""

    def __init__(self, detector, fps: float = 30.0, start: float = 100.0, **body_kwargs):
        self.detector = detector
        self.dt = 1.0 / fps
        self.now = start
        self.body_kwargs = body_kwargs
        self.events = []
        self.phases = []

    def frame(self, wrist, elbow, **overrides):
        kwargs = dict(self.body_kwargs)
        kwargs.update(overrides)
        points, vis = body_points(wrist, elbow, **kwargs)
        state = self.detector.update(self.now, points, vis, ASPECT)
        self.phases.append(state.phase)
        if state.event is not None:
            self.events.append(state.event)
        self.now += self.dt
        return state

    def hold(self, wrist, elbow, seconds, **overrides):
        state = None
        for _ in range(max(1, round(seconds / self.dt))):
            state = self.frame(wrist, elbow, **overrides)
        return state

    def move(self, wrist_a, elbow_a, wrist_b, elbow_b, seconds, **overrides):
        steps = max(2, round(seconds / self.dt))
        state = None
        for i in range(1, steps + 1):
            t = ease(i / steps)
            state = self.frame(lerp(wrist_a, wrist_b, t), lerp(elbow_a, elbow_b, t), **overrides)
        return state


READY_WRIST, READY_ELBOW = (0.25, 0.85), (0.35, 0.50)
FH_LOAD_WRIST, FH_LOAD_ELBOW = (1.05, 0.55), (0.62, 0.40)
FH_FINISH_WRIST, FH_FINISH_ELBOW = (-0.55, 0.35), (-0.10, 0.30)
BH_LOAD_WRIST, BH_LOAD_ELBOW = (-0.55, 0.75), (-0.05, 0.50)
BH_FINISH_WRIST, BH_FINISH_ELBOW = (1.00, 0.30), (0.55, 0.25)
SERVE_LOAD_WRIST, SERVE_LOAD_ELBOW = (0.35, -1.15), (0.45, -0.45)
SERVE_FINISH_WRIST, SERVE_FINISH_ELBOW = (-0.20, 0.70), (0.15, 0.45)
