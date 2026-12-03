"""A picture asked for with no values: the setup drawn from school defaults, as an illustration.

"Show me an animation of two carts colliding and sticking together", "Draw a ray diagram for
an object between F and 2F in front of a convex lens", "Draw a transverse wave and label its
wavelength and amplitude" and "Draw a battery with two bulbs in parallel" state no value, so
no scene could be held to one, and each got "I couldn't draw this diagram" (physics round,
2026-12-02). A textbook draws such a picture with numbers of its own choosing; so does the
server, from the defaults below, and titles it an illustration (``ILLUSTRATION_KEY``), so no
one reads its numbers as the question's.

The read (or the reply) names the setup and only what the question's words say of it:
{"kind": "illustration", "of": "lens", "object": "between F and 2F"}; a scene or a circuit
block with no values of its own is read the same way. An illustration is drawn only when
the student asked to see the picture and the question states no quantity of a kind the
picture shows: a question that gives a value has its own picture, or none.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.physics.scene_drawing.kinds import SCENES, Quantities
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import (
    CircuitNode,
    CircuitSource,
    CircuitSpec,
    SimulationBlockSpec,
)
from app.modules.physics.solvers.optics_scenes import lens_scene, mirror_image_scene
from app.modules.physics.solvers.wave_scenes import marked_wave
from app.services.glyphs import TO_SUBSCRIPT

logger = logging.getLogger(__name__)

ILLUSTRATION_KEY = "illustration"
ILLUSTRATION_TITLE = "Illustration (no values given)"

_G = (9.81, "m/s^2")
# Each scene's school defaults, as the reader would have read them (parameter -> value, unit).
_DEFAULTS: dict[str, Quantities] = {
    "projectile": {"v0": (20.0, "m/s"), "angle": (45.0, "deg"), "g": _G},
    "incline": {"angle": (30.0, "deg"), "mu": (0.2, ""), "m": (2.0, "kg"), "g": _G},
    "atwood": {"m1": (3.0, "kg"), "m2": (2.0, "kg"), "g": _G},
    "collision": {"m1": (2.0, "kg"), "v1": (3.0, "m/s"), "m2": (1.0, "kg"), "v2": (0.0, "m/s")},
    "pendulum": {"L": (1.0, "m"), "g": _G},
    "refraction": {"n1": (1.0, ""), "n2": (1.5, ""), "angle": (40.0, "deg")},
    "banked_curve": {"angle": (15.0, "deg")},
    "table_pulley": {"m1": (4.0, "kg"), "m2": (2.0, "kg")},
}
# A launch the words call horizontal: off a ledge.
_HORIZONTAL = {"v0": (10.0, "m/s"), "angle": (0.0, "deg"), "h0": (20.0, "m"), "g": _G}
# A lens's or a concave mirror's object, by where the words put it, in focal lengths of 10 cm.
_FOCAL_CM = 10.0
_OBJECT_AT: dict[str, float] = {"beyond 2f": 25.0, "at 2f": 20.0, "between f and 2f": 15.0}
_OPTICS = ("lens", "concave_mirror")
# The quantities a picture shows, beyond its scene's parts: a question stating one of them has
# its own picture.
_SHOWN: dict[str, tuple[str, ...]] = {
    "circuit": ("V", "Ω", "A"),
    "wave": ("m", "Hz", "m/s", "s"),
    "lens": ("m",),
    "concave_mirror": ("m",),
}
_LABEL_MOST = 24
_BULB = re.compile(r"\b(?:bulbs?|lamps?|lights?)\b", re.IGNORECASE)


class _Asked(BaseModel):
    """What the words say of the setup: never a value."""

    model_config = ConfigDict(extra="ignore")

    of: str
    sticks: bool | None = None
    elastic: bool | None = None
    horizontal: bool | None = None
    frictionless: bool | None = None
    object: str | None = None
    arrangement: Literal["series", "parallel"] | None = None
    parts: Literal["bulb", "resistor"] | None = None
    count: int | None = Field(default=None, ge=2, le=4)
    wave: str | None = None


def illustrated(descriptions: Sequence[str], texts: Sequence[str]) -> list[SimulationBlockSpec]:
    """The first description's illustration that the question leaves room for; none when
    every description names no setup the server illustrates, or the question states a
    value the picture would show."""
    for body in descriptions:
        asked = _asked(body)
        if asked is None or _states_values(asked.of, texts):
            continue
        specs = _drawn(asked)
        if specs:
            logger.info("physics illustration drawn: %s", asked.of)
            return [_titled(spec) for spec in specs]
    return []


def _asked(body: str) -> _Asked | None:
    """The setup one block names with no values: an illustration block, a scene block with
    none, or a circuit block (its arrangement and its parts, never its values)."""
    try:
        data: Any = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    kind = data.get("kind")
    if kind == "scene" and not data.get("values"):
        data = {**data, "of": data.get("scene")}
    elif kind == "circuit" and isinstance(data.get("resistors"), list):
        names = " ".join(str(part) for part in data["resistors"])
        data = {
            "of": "circuit",
            "arrangement": data.get("arrangement"),
            "count": len(data["resistors"]),
            "parts": "bulb" if _BULB.search(names) else "resistor",
        }
    elif kind != ILLUSTRATION_KEY:
        return None
    try:
        return _Asked.model_validate(data)
    except ValidationError:
        return None


def _states_values(of: str, texts: Sequence[str]) -> bool:
    """A text states a quantity of a kind the picture of ``of`` shows (or a decimal, which
    may be its coefficient or index)."""
    samples = list(_SHOWN.get(of, ()))
    scene = SCENES.get(of)
    if scene is not None:
        samples += [part.sample for part in scene.parts.values()]
    shown = {dimension_of(sample) for sample in samples}
    return any(
        given.dimension in shown
        for text in texts
        if text and text.strip()
        for given in Stated.of(text).left
    )


def _drawn(asked: _Asked) -> list[SimulationBlockSpec]:
    if asked.of == "circuit":
        return _circuit(asked)
    if asked.of == "wave":
        return _wave(asked)
    if asked.of in _OPTICS:
        return _optics(asked)
    defaults = _DEFAULTS.get(asked.of)
    if defaults is None:
        return []
    values = dict(defaults)
    if asked.of == "collision":
        if bool(asked.sticks) == bool(asked.elastic):
            return []  # how they collide is the picture: never a guess
        values["elastic"] = (1.0 if asked.elastic else 0.0, "")
    if asked.of == "projectile" and asked.horizontal:
        values = dict(_HORIZONTAL)
    if asked.of == "incline" and asked.frictionless:
        values["mu"] = (0.0, "")
    return SCENES[asked.of].draw(values)


def _optics(asked: _Asked) -> list[SimulationBlockSpec]:
    """A converging lens or a concave mirror with its object where the words put it
    (beyond 2F when they put it nowhere); an object at F or inside it draws nothing."""
    where = " ".join((asked.object or "beyond 2F").lower().split())
    u = _OBJECT_AT.get(where)
    if u is None:
        return []
    f = _FOCAL_CM
    v = 1 / (1 / f - 1 / u)
    build = lens_scene if asked.of == "lens" else mirror_image_scene
    return build(u, f, round(v, 6), "cm")


def _circuit(asked: _Asked) -> list[SimulationBlockSpec]:
    """A battery and its two to four bulbs or resistors, in series or in parallel."""
    if asked.arrangement is None:
        return []
    count = asked.count or 2
    bulbs = asked.parts == "bulb"
    parts = [
        CircuitNode(
            part="bulb" if bulbs else "resistor",
            label=None if bulbs else f"R{str(n).translate(TO_SUBSCRIPT)}",
        )
        for n in range(1, count + 1)
    ]
    load = (
        CircuitNode(series=parts) if asked.arrangement == "series" else CircuitNode(parallel=parts)
    )
    noun = "bulbs" if bulbs else "resistors"
    spec = CircuitSpec(source=CircuitSource(kind="battery"), load=load)
    alt = f"A battery with {count} {noun} in {asked.arrangement}."
    return [SimulationBlockSpec(type="circuit", circuit=spec, alt=alt)]


def _wave(asked: _Asked) -> list[SimulationBlockSpec]:
    """A transverse wave, its wavelength and amplitude marked by their letters."""
    if asked.wave not in (None, "transverse"):
        return []  # a longitudinal or a standing wave is another picture
    alt = (
        "A transverse wave: its wavelength λ from crest to crest, its amplitude A from the "
        "rest line."
    )
    return [marked_wave(1.0, 0.25, ("λ", "A"), alt)]


def described_wave(body: str, texts: Sequence[str]) -> list[SimulationBlockSpec]:
    """A transverse wave a block describes by the values the question states:
    {"kind": "wave", "wavelength": "2 m", "amplitude": "0.5 m"}, each held to a length the
    question states; a value it does not state draws nothing. One left out is marked by its
    letter alone."""
    try:
        data: Any = json.loads(body)
    except ValueError:
        return []
    if not isinstance(data, dict) or data.get("kind") != "wave":
        return []
    written = {name: data.get(name) for name in ("wavelength", "amplitude")}
    if not any(written.values()) or set(data) - {"kind", "wavelength", "amplitude", "wave"}:
        return []
    for text in [t for t in texts if t and t.strip()]:
        stated = Stated.of(text)
        held = {name: stated.take(str(value), "m") for name, value in written.items() if value}
        if any(given is None for given in held.values()):
            continue
        lam, amp = held.get("wavelength"), held.get("amplitude")
        lam_si = (lam.si if lam is not None and lam.si is not None else None) or 1.0
        amp_si = (amp.si if amp is not None and amp.si is not None else None) or 0.25 * lam_si
        if not (math.isfinite(lam_si) and lam_si > 0 and amp_si > 0):
            return []
        labels = (
            _label("λ", written["wavelength"]) if lam is not None else "λ",
            _label("A", written["amplitude"]) if amp is not None else "A",
        )
        alt = f"A transverse wave: wavelength {labels[0]}, amplitude {labels[1]}."
        return [marked_wave(lam_si, amp_si, labels, alt)]
    return []


def _label(letter: str, value: object) -> str:
    """ "λ = 2 m", or the letter alone when the value is too long for a label."""
    label = f"{letter} = {str(value).strip()}"
    return label if len(label) <= _LABEL_MOST else letter


def _titled(spec: SimulationBlockSpec) -> SimulationBlockSpec:
    alt = f"An illustration, with typical values: {spec.alt}" if spec.alt else None
    return spec.model_copy(
        update={
            "title": ILLUSTRATION_TITLE,
            "title_key": ILLUSTRATION_KEY,
            "alt": alt[:300] if alt else None,
        }
    )
