"""Validate the figure reader's semantic roles against all original quantities."""

import math
import re
from collections.abc import Callable, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.force_pictures import supported_body
from app.modules.physics.givens import scan_givens
from app.modules.physics.numbers import normalize_physics_numbers
from app.modules.physics.scene_drawing.lamp_network import lamp_network
from app.modules.physics.scene_drawing.schematics.concepts import coil, convection, split_magnet
from app.modules.physics.scene_drawing.schematics.instruments import levels, vernier
from app.modules.physics.scene_drawing.schematics.media import buoyancy, echo, shadow
from app.modules.physics.scene_drawing.timed_path import timed_path
from app.modules.physics.scene_drawing.values import dimension_of, plain_text
from app.modules.physics.schemas import SimulationBlockSpec
from app.services.law_binding.givens import Given

SETUP_CONTRACT = """
Return only JSON {"draw": {"kind":"setup","system":"...","roles":[]}} or {"draw":null}.
Classify the physical configuration, not the words used.
Prefer this block whenever the requested setup fits, in any language:
{"kind":"setup","system":"...","roles":["..."]}
Give one role per numeric input in the exact order it occurs in the user's text.
Use the role names below. No numeric outputs or coordinates. Do not silently drop
constraints, choose between alternatives or substitute a different system.
* vernier: direct scale with 1 mm main divisions. main (main reading), division
  (coincident index including ordinal), step (least count), optional error (signed
  zero error, not a correction).
* cylinder: fluid displacement readings before, after.
* echo: single stationary round trip only. speed, round_trip (total elapsed time).
* shadow: point source, upright obstacle, screen. distance (source to obstacle),
  height (object), and either gap (object to screen) or screen (source to screen).
* buoyancy: homogeneous object in separate fluids. mass, volume, fluid (first
  liquid density), optional second (second liquid density).
* position: position/displacement vs time from one origin, uniform travel along
  one axis. Repeat east/west/north/south for each leg's length followed by
  duration for its time. Use pause for each rest duration. East or north positive.
The following systems use roles=[]:
* supported: free-body view of one body on a horizontal support with only weight
  and normal force. Forces on its support are not forces on the selected body.
* convection_left / convection_right: single bottom heater on the specified side.
* split_magnet: bar magnet cut across its length in two. coil: solenoid showing
  conventional current and poles. Both require a free choice of orientation.
* lamps: single battery and bank of identical resistive lamps in series or
  parallel. The server reads the network itself. Show the initial circuit before
  any hypothetical removal.
Only use ROLE NAMES in roles. For example
{"draw":{"kind":"setup","system":"position","roles":["north","duration","pause","south","duration"]}}
Never put values or units into roles.
"""


class Setup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["setup"]
    system: str = Field(max_length=24)
    roles: list[str] = Field(max_length=24)


Render = Callable[[dict[str, float]], SimulationBlockSpec | None]
_VERNIER = {"main": "m", "division": "", "step": "m"}
_SHADOW = {"distance": "m", "height": "m"}
_FLOAT = {"mass": "kg", "volume": "m³", "fluid": "kg/m³"}
_LAYOUTS: dict[str, tuple[Render, tuple[dict[str, str], ...]]] = {
    "vernier": (vernier, (_VERNIER, _VERNIER | {"error": "m"})),
    "cylinder": (levels, ({"before": "m³", "after": "m³"},)),
    "echo": (echo, ({"speed": "m/s", "round_trip": "s"},)),
    "shadow": (shadow, (_SHADOW | {"gap": "m"}, _SHADOW | {"screen": "m"})),
    "buoyancy": (buoyancy, (_FLOAT, _FLOAT | {"second": "kg/m³"})),
}


def _indices(text: str) -> str:
    """Strip a numeric ordinal suffix without relying on the surrounding sentence."""
    return re.sub(r"\b(\d+)(?:st|nd|rd|th|[ºª])\b", r"\1", text, flags=re.I)


def setup_prompt(question: str) -> str | None:
    """Only attempt a specialized read for dimensions an available layout could use."""
    text = normalize_physics_numbers(plain_text(question))
    if not text or len(text) > 4000:
        return None
    text = _indices(text)
    givens = scan_givens(text)
    if not givens:
        return SETUP_CONTRACT
    if len(givens) > 24:
        return None
    dims = sorted(g.dimension or "" for g in givens)
    if dimension_of("V") in dims:
        return SETUP_CONTRACT if dimension_of("Ω") in dims else None
    inputs = ", ".join(f"{g.value:g} {g.unit}".strip() for g in givens)
    prompt = SETUP_CONTRACT + f"\nInput order for roles (do not reorder): [{inputs}]."
    if set(dims) == {dimension_of("m"), dimension_of("s")}:
        return prompt
    for _, layouts in _LAYOUTS.values():
        for units in layouts:
            expected = sorted((dimension_of(u) or "") if u else "" for u in units.values())
            if dims == expected:
                return prompt
    return None


def _measurements(
    roles: list[str], givens: list[Given], units: dict[str, str]
) -> dict[str, float] | None:
    if len(units) != len(roles) or units.keys() != set(roles):
        return None
    # If every dimension is distinct, it identifies its own quantity.
    # Same-dimension roles always retain their original positional binding.
    by_dimension = {dimension_of(u): name for name, u in units.items() if u}
    if len(by_dimension) == len(units):
        roles = [by_dimension.get(g.dimension, "") if g.dimension else "" for g in givens]
        if set(roles) != units.keys():
            return None
    held = {}
    for name, g in zip(roles, givens, strict=True):
        unit = units[name]
        if unit:
            if g.dimension != dimension_of(unit) or g.si is None:
                return None
            value = g.si
        elif not g.unit:
            value = g.value
        else:
            return None
        if not math.isfinite(value):
            return None
        held[name] = value
    return held


def setup_scene(
    descriptions: Sequence[str], question: str
) -> SimulationBlockSpec | GraphBlockSpec | None:
    if len(descriptions) != 1 or len(question) > 4000:
        return None
    try:
        setup = Setup.model_validate_json(descriptions[0])
    except ValidationError:
        return None
    text = normalize_physics_numbers(plain_text(question))
    if not text:
        return None
    system, roles = setup.system, setup.roles
    if system == "lamps" and not roles:
        return lamp_network(text)
    givens = scan_givens(_indices(text))
    if len(roles) != len(givens):
        return None
    if system == "position":
        return timed_path(roles, givens)
    if system in _LAYOUTS:
        render, layouts = _LAYOUTS[system]
        for units in layouts:
            if data := _measurements(roles, givens, units):
                return render(data)
        return None
    if roles:
        return None
    if system in ("convection_left", "convection_right"):
        return convection(system == "convection_left")
    if system == "supported":
        return supported_body(text)
    if system == "coil":
        return coil()
    if system == "split_magnet":
        return split_magnet()
    return None
