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

from app.modules.physics.display import GIVEN_FIGURES, plain_number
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
from app.services.law_binding.givens import Given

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
    "banked_curve": {"angle": (15.0, "deg")},
    "table_pulley": {"m1": (4.0, "kg"), "m2": (2.0, "kg")},
}
# A launch the words call horizontal: off a ledge.
_HORIZONTAL = {"v0": (10.0, "m/s"), "angle": (0.0, "deg"), "h0": (20.0, "m"), "g": _G}
# A lens's or a concave mirror's object, by where the words put it, in focal lengths of 10 cm.
_FOCAL_CM = 10.0
_OBJECT_AT: dict[str, float] = {"beyond 2f": 25.0, "at 2f": 20.0, "between f and 2f": 15.0}
_OPTICS = ("lens", "concave_mirror")
_LABEL_MOST = 24
_LENGTH = dimension_of("m")
# "2F": a lens's or a mirror's point at twice its focal length, written as a figure marks it.
_FOCAL_MARK = re.compile(r"\b\d?F\b")
# A count of parts or bodies: "2 bulbs", "3 resistors", "two carts".
_COUNT = re.compile(r"\b\d\s+[a-z]+s\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d")
_ALIKE = re.compile(r"\b(?:equal|identical|same)\b", re.IGNORECASE)
_BULB = re.compile(r"\b(?:bulbs?|lamps?)\b", re.IGNORECASE)
_OTHER_PART = re.compile(
    r"\b(?:resistors?|resistances?|capacitors?|ldr|thermistors?|diodes?|motors?|buzzers?)\b",
    re.IGNORECASE,
)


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
        if asked is None or _states_values(texts):
            continue
        if asked.of == "circuit":
            words = " ".join(text or "" for text in texts)
            bulbs, others = _BULB.search(words), _OTHER_PART.search(words)
            if bulbs and others:
                continue  # parts of two kinds: no picture of one kind stands for them
            if bulbs:
                # The question's bulbs, whatever the block named its parts ("R1", "R2").
                asked = asked.model_copy(update={"parts": "bulb"})
        specs = _drawn(asked)
        if specs:
            logger.info("physics illustration drawn: %s", asked.of)
            return [_titled(spec) for spec in specs]
    return []


def stated_scenes(descriptions: Sequence[str], texts: Sequence[str]) -> list[str]:
    """Each illustration block of a scene whose question does state its values, as the scene
    block of those values: the read named the setup and left its values out ("Animate a
    simple pendulum 1 m long swinging" read as an illustration of a pendulum). A part takes
    the one stated quantity of its kind; a scene with two parts of one kind (two masses, a
    lens's two lengths) or two such quantities stated is left alone. The block is then held
    to the question as any scene is (``describe``): nothing here is drawn unchecked."""
    blocks: list[str] = []
    for body in descriptions:
        asked = _asked(body)
        kind = SCENES.get(asked.of) if asked is not None else None
        if asked is None or kind is None or not _states_values(texts):
            continue
        values = _values_by_kind(kind.parts, " ".join(t for t in texts[:1] if t))
        if values:
            flags = {
                f: getattr(asked, f)
                for f in ("sticks", "elastic", "horizontal")
                if getattr(asked, f)
            }
            blocks.append(
                json.dumps({"kind": "scene", "scene": asked.of, "values": values, **flags})
            )
    return blocks


def _values_by_kind(parts: Any, text: str) -> dict[str, str]:
    """The stated value of each part, by its unit's kind; {} when a required part has none or
    two parts or two stated values share a kind."""
    kinds = [dimension_of(part.sample) for part in parts.values()]
    if len(set(kinds)) != len(kinds):
        return {}
    left = Stated.of(text).left
    values: dict[str, str] = {}
    for name, part in parts.items():
        found = [g for g in left if g.dimension == dimension_of(part.sample)]
        if len(found) > 1 or (part.required and not found):
            return {}
        if found and name != "g":
            values[name] = f"{plain_number(found[0].value, GIVEN_FIGURES)} {found[0].unit}".strip()
    return values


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


def _states_values(texts: Sequence[str]) -> bool:
    """A text states a value: any number but a lens's marked point ("between F and 2F") and a
    count of parts ("2 bulbs"), or bodies said to be alike ("equal masses"). The picture's
    defaults would contradict it ("A pendulum has a period of 3 s" is no 1 m pendulum swinging
    every 2.01 s; "masses 3 and 5" no 3 kg and 2 kg), and its title says none was given."""
    for text in texts:
        plain = _FOCAL_MARK.sub(" ", _COUNT.sub(" ", text or ""))
        if _NUMBER.search(plain) or _ALIKE.search(plain):
            return True
    return False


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
    """A converging lens or a concave mirror with its object where the words put it; an
    object at F or inside it, or put nowhere, draws nothing (a magnifying glass is no real
    image beyond 2F)."""
    where = " ".join((asked.object or "").lower().split())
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
    if data.get("wave") not in (None, "transverse"):
        return []  # a longitudinal or a standing wave is another picture
    for text in [t for t in texts if t and t.strip()]:
        stated = Stated.of(text)
        held = {name: stated.take(str(value), "m") for name, value in written.items() if value}
        if any(given is None for given in held.values()):
            continue
        # Every length the question states is the wave's: a rope's 2 m labelled as the
        # wavelength beside an unused 0.1 m amplitude is another picture (review).
        if any(given.dimension == _LENGTH for given in stated.left):
            return []
        lam, amp = held.get("wavelength"), held.get("amplitude")
        lam_si = lam.si if lam is not None and lam.si is not None else 1.0
        amp_si = amp.si if amp is not None and amp.si is not None else 0.25 * lam_si
        if not (math.isfinite(lam_si) and lam_si > 0 and math.isfinite(amp_si) and amp_si > 0):
            return []
        # Labelled with the question's own value and unit, never the block's words.
        labels = (
            _label("λ", _shown(lam)) if lam is not None else "λ",
            _label("A", _shown(amp)) if amp is not None else "A",
        )
        alt = f"A transverse wave: wavelength {labels[0]}, amplitude {labels[1]}."
        return [marked_wave(lam_si, amp_si, labels, alt)]
    return []


def _shown(given: Given) -> str:
    return f"{plain_number(given.value, GIVEN_FIGURES)} {given.unit}".strip()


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
