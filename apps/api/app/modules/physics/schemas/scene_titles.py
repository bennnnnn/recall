"""The scene titles the phone translates (``rich.scene_title_<key>``)."""

from __future__ import annotations

from typing import Literal

# Titles the client translates. A scene sets the one that names it; the
# English `title` stays for clients that do not know the key.
TitleKey = Literal[
    "projectile",
    "free_fall",
    "thrown_up",
    "thrown_down",
    "orbit",
    "satellite",
    "circular_motion",
    "collision",
    "recoil",
    # Bodies on one level line (``solvers/line_scenes.py``), on the collision scene's track.
    "straight_line",
    "incline",
    "moments",
    "free_body",
    "height",
    "atwood",
    "forces",
    "components",
    "spring",
    "pendulum",
    "circuit",
    "lens",
    "mirror",
    "refraction",
    "internal_reflection",
    "wave",
    "standing_wave",
    "buoyancy",
    "charges",
    "electric_field",
    # A current's field round a straight wire (``solvers/wire_field.py``).
    "magnetic_field",
    # A vector picture a reply describes (``scene_drawing.vectors``).
    "velocities",
    "displacements",
    "momentum",
    "before_collision",
    "after_collision",
    # A picture asked for with no values, drawn from school defaults (``illustration``).
    "illustration",
]
