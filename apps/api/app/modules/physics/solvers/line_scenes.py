"""Bodies moving along one level line: one builder for every such motion, from signed values.

Each body is a start position, a signed velocity and a signed acceleration on one line, right
positive. The same three numbers give every situation: a cart pushed from rest speeds up (u = 0,
a > 0), a skater glides (a = 0), a braked car slows to a stop and stays (``halts``), a body a
constant force pushes back turns round (a against u, no ``halts``), and two bodies make a chase
or a meeting. The scene is the collision scene's track (its renderer walks bodies along a
line), sampled here; the phone draws the samples and re-derives nothing.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.modules.physics.display import plain_number
from app.modules.physics.schemas import SimulationBlockSpec, SimulationBody, SimulationVector

_SAMPLES = 61
# The question asks to see the motion: "animate the cart", "an animation", "simulate it".
# Never "in motion", which describes a body ("an object in motion at 3 m/s").
SEES_MOTION = re.compile(r"\b(?:animat\w*|simulat\w*)\b", re.IGNORECASE)


@dataclass(frozen=True)
class LineBody:
    """One body: x₀, u and a along the line, right positive. ``halts``: what slows it (brakes,
    friction) stops it and holds it, so it never turns back."""

    u: float
    a: float = 0.0
    x0: float = 0.0
    halts: bool = False
    label: str | None = None

    def at(self, t: float) -> float:
        if self.halts and self.a and self.u * self.a < 0:
            t = min(t, -self.u / self.a)
        return self.x0 + self.u * t + 0.5 * self.a * t * t


def _measures(
    body: LineBody, track: list[float], t_end: float, gap: float
) -> list[SimulationVector]:
    """Signed displacement below the track, constant acceleration above it.

    They describe the whole run. A brake that lets the body rest before
    the end has no single acceleration for the whole time.
    """
    vectors = []
    delta = track[-1] - track[0]
    if delta:
        vectors.append(
            SimulationVector(
                anchor=[track[0], -gap],
                dx=delta,
                dy=0,
                role="measure",
                label=f"Δx = {plain_number(delta)} m",
            )
        )
    if body.a and not (body.halts and 0 < -body.u / body.a < t_end):
        vectors.append(
            SimulationVector(
                anchor=[(max(track) + min(track)) / 2, gap],
                dx=body.a,
                dy=0,
                role="motion",
                label=f"a = {plain_number(body.a)} m/s²",
            )
        )
    return vectors


def line_scene(bodies: Sequence[LineBody], t_end: float, *, alt: str) -> SimulationBlockSpec | None:
    """The bodies walked from t = 0 to ``t_end``; None when there is nothing to show (no time,
    nothing moving, or more than two bodies)."""
    if not 1 <= len(bodies) <= 2 or not t_end > 0:
        return None
    times = [t_end * i / (_SAMPLES - 1) for i in range(_SAMPLES)]
    tracks = [[body.at(t) for t in times] for body in bodies]
    xs = [x for track in tracks for x in track]
    span = max(xs) - min(xs)
    if span <= 0:
        return None
    radius = span * 0.04
    # Two bodies run in two lanes, so a chase that closes the gap shows them side by side.
    lanes = [0.0] if len(bodies) == 1 else [radius * 1.4, -radius * 1.4]
    scene_bodies = [
        SimulationBody(
            path=[[round(x, 4), lane] for x in track],
            radius=radius,
            label=body.label,
            role="primary" if index == 0 else "secondary",
        )
        for index, (body, track, lane) in enumerate(zip(bodies, tracks, lanes, strict=True))
    ]
    margin = radius * 3
    lo, hi = min(xs) - margin, max(xs) + margin
    half_height = max((hi - lo) * 0.18, radius * 4)
    return SimulationBlockSpec(
        type="collision",
        title="Straight-Line Motion",
        title_key="straight_line",
        bodies=scene_bodies,
        vectors=_measures(bodies[0], tracks[0], t_end, 3 * radius) if len(bodies) == 1 else [],
        x_min=lo,
        x_max=hi,
        y_min=-half_height,
        y_max=half_height,
        arrows=["velocity"],
        arrow_labels={"velocity": "v"},
        alt=alt,
    )
