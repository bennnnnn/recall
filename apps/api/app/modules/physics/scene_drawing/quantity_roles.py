"""Validate the figure reader's semantic roles against all original quantities."""

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.bodies import WATER_DENSITY, names_only_water
from app.modules.physics.extractors.launch_direction import moving_sense
from app.modules.physics.extractors.surface_gravity import gravity_at
from app.modules.physics.force_pictures import supported_body
from app.modules.physics.givens import scan_givens
from app.modules.physics.numbers import normalize_physics_numbers
from app.modules.physics.scene_drawing.contract import MOTION_DRAW_CONTRACT
from app.modules.physics.scene_drawing.lab_plot import (
    FIT_CONTRACT,
    fit_note,
    lab_plot,
    measurement_text,
    paired_lists,
)
from app.modules.physics.scene_drawing.lamp_network import lamp_network
from app.modules.physics.scene_drawing.measured_lessons import (
    LESSON_CONTRACT,
    PROJECTIONS,
    angled_launch,
    horizontal_launch,
    launch_gravity,
    resolve,
    string_mode,
)
from app.modules.physics.scene_drawing.paired_lessons import PAIR_CONTRACT, paired_lesson
from app.modules.physics.scene_drawing.role_bindings import measurements, role_orders
from app.modules.physics.scene_drawing.schematics.applied import (
    concave,
    interface,
    longitudinal,
    orbit,
    press,
)
from app.modules.physics.scene_drawing.schematics.concepts import coil, convection, split_magnet
from app.modules.physics.scene_drawing.schematics.instruments import levels, vernier
from app.modules.physics.scene_drawing.schematics.media import buoyancy, echo, shadow
from app.modules.physics.scene_drawing.schematics.models import matter, prism
from app.modules.physics.scene_drawing.schematics.motor import MOTOR_CONTRACT, motor
from app.modules.physics.scene_drawing.timed_path import timed_path
from app.modules.physics.scene_drawing.values import dimension_of, plain_text
from app.modules.physics.schemas import SimulationBlockSpec
from app.services.law_binding.givens import Given
from app.services.stem.problem_numbers import item_number
from app.services.text.number_text import count_word_pattern, number_word_value

_MEASURED = (
    LESSON_CONTRACT
    + """
* orbit: uniform motion on a horizontal circle, mass, radius, speed.
  Show only the stated initial case, never a hypothetical change of speed.
  Use only for free choice of orientation and constant speed around one lap.
* press: hydraulic force transfer between level pistons. For a qualitative
  explanation without measurements no inputs are needed. Otherwise A1 (input area), A2
  (output area), F1 (input force). Identify input by where the force acts.
* concave: one concave mirror, real object distance d_obj and focal length focal.
* interface: single refracting boundary, indices n1 (incident) and n2 (transmitted),
  angle (incidence measured from the normal, never from the surface).
* longitudinal: travelling compression wave. wavelength (compression spacing),
  cycles (count of oscillations), duration (elapsed time for those oscillations).
* vernier: direct scale with 1 mm main divisions. main (main reading), division
  (coincident index including ordinal), step (least count), optional error (signed
  zero error, not a correction).
* cylinder: fluid displacement readings before, after.
* echo: single stationary round trip. Give two of speed, round_trip (elapsed
  time for the return), distance (one way to the reflecting surface).
* shadow: point source, upright obstacle, screen. distance (source to obstacle),
  height (object), and either gap (object to screen) or screen (source to screen).
* buoyancy: homogeneous object in separate fluids. mass, volume, fluid (first
  liquid density), optional second (second liquid density). Omit fluid only for
  ordinary water if no density is stated.
"""
)

SETUP_CONTRACT = (
    """
Classify the physical configuration, not the words used.
Prefer this block whenever the requested setup fits, in any language:
{"kind":"setup","system":"...","roles":["..."]}
Give a role per measurement in input order. Exclude exercise numbers and part labels.
Use the role names below. No numeric outputs or coordinates. Do not silently drop
constraints, choose between alternatives or substitute a different system.
"""
    + _MEASURED
    + """
* position: position/displacement vs time from one origin, uniform travel along
  one axis. Repeat east/west/north/south for each leg's length followed by
  duration for its time. Use pause for each rest duration. East or north positive.
The following systems use roles=[]:
* supported: free-body view of one body on a horizontal support with only weight
  and normal force. Forces on its support are not forces on the selected body.
* convection_left / convection_right: single bottom heater on the specified side.
* split_magnet: bar magnet cut across its length in two. coil: solenoid showing
  conventional current and poles. Both require a free choice of orientation.
  A solenoid is stationary and creates a field. Never substitute it for a
  device with a moving conductor, an external field or changing flux.
* matter: any qualitative physical transition or comparison between solid,
  liquid and gas. Includes named substances and sequences of transitions.
  Use one particle model to show all the states, regardless of the order
  in the story. Exclude molecular structures, reactions or lattice geometry.
* prism: ordinary dispersion of white light by a triangular glass prism.
Use these illustrations only when their orientation is free.
* lamps: single battery and bank of identical resistive lamps in series or
  parallel. The server reads the network itself. Show the initial circuit before
  any hypothetical removal.
"""
    + MOTOR_CONTRACT
    + """
Only use ROLE NAMES in roles. For example
{"draw":{"kind":"setup","system":"position","roles":["north","duration","pause","south","duration"]}}
Never put values or units into roles.
"""
)


class _System(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["setup"]
    system: str = Field(max_length=24)


class Setup(_System):
    roles: list[str] = Field(max_length=24)


class _Comparison(Setup):
    reverse: bool = False


class _Choice(_System):
    choice: int = Field(ge=1)


_READ = TypeAdapter(Setup | _Choice)


Render = Callable[[dict[str, float]], SimulationBlockSpec | None]
_VERNIER = {"main": "m", "division": "", "step": "m"}
_SHADOW = {"distance": "m", "height": "m"}
_BODY = {"mass": "kg", "volume": "m³"}
_FLOAT = _BODY | {"fluid": "kg/m³"}
_LAUNCH = {"height": "m", "speed": "m/s"}
_MODE = {"length": "m", "loops": ""}
_COUNT = re.compile(rf"\b(?:{count_word_pattern()})\b", re.I)
_LAYOUTS: dict[str, tuple[Render, tuple[dict[str, str], ...]]] = {
    "resolve": (resolve, PROJECTIONS),
    "angled_launch": (
        angled_launch,
        tuple(
            {"speed": "m/s", "angle": "degree"} | height | gravity
            for height in ({}, {"height": "m"})
            for gravity in ({}, {"g": "m/s²"})
        ),
    ),
    "horizontal_launch": (horizontal_launch, (_LAUNCH, _LAUNCH | {"g": "m/s²"})),
    "string_mode": (
        string_mode,
        tuple(
            _MODE | frequency | ends
            for frequency in ({}, {"frequency": "Hz"})
            for ends in ({}, {"ends": ""})
        ),
    ),
    "orbit": (orbit, ({"mass": "kg", "radius": "m", "speed": "m/s"},)),
    "press": (press, ({"A1": "m²", "A2": "m²", "F1": "N"},)),
    "concave": (concave, ({"d_obj": "m", "focal": "m"},)),
    "interface": (interface, ({"n1": "", "n2": "", "angle": "degree"},)),
    "longitudinal": (longitudinal, ({"wavelength": "m", "cycles": "", "duration": "s"},)),
    "vernier": (vernier, (_VERNIER, _VERNIER | {"error": "m"})),
    "cylinder": (levels, ({"before": "m³", "after": "m³"},)),
    "echo": (
        echo,
        (
            {"speed": "m/s", "round_trip": "s"},
            {"distance": "m", "round_trip": "s"},
            {"distance": "m", "speed": "m/s"},
        ),
    ),
    "shadow": (shadow, (_SHADOW | {"gap": "m"}, _SHADOW | {"screen": "m"})),
    "buoyancy": (buoyancy, (_BODY, _FLOAT, _FLOAT | {"second": "kg/m³"})),
}


def _indices(text: str) -> str:
    """Strip a numeric ordinal suffix without relying on the surrounding sentence."""
    return re.sub(r"\b(\d+)(?:st|nd|rd|th|[ºª])\b", r"\1", text, flags=re.I)


def _inputs(text: str) -> list[Given]:
    """A homework label has no physical role. Keep every measurement and assigned value."""
    text = _indices(text)
    return [
        replace(g, unit="m/s²", dimension=dimension_of("m/s²"), si=g.value)
        if not g.unit and gravity_at(text, g.start, g.end)
        else g
        for g in scan_givens(text)
        if g.unit
        or not (
            item_number(text, g.start, g.end)
            or (text[: g.start].rstrip().endswith("#") and text[g.end : g.end + 1] in "?.):,")
        )
    ]


def _with_counts(text: str, givens: list[Given]) -> list[Given]:
    """Keep counts in measurement order, including any stated number of ends."""
    if not any(g.dimension == dimension_of("m") for g in givens):
        return givens
    expanded = _COUNT.sub(lambda m: str(number_word_value(m[0])), text)
    return _inputs(expanded) if expanded != text else givens


def measurement_note(question: str) -> str | None:
    source = plain_text(question)
    text = measurement_text(source)
    return fit_note(text, _inputs(text)) if text else None


def setup_prompt(question: str) -> str | None:
    """Only attempt a specialized read for dimensions an available layout could use."""
    source = plain_text(question)
    text = normalize_physics_numbers(source)
    if not text or source.count(";") >= 4:
        readings = measurement_text(source)
        if readings and paired_lists(readings, _inputs(readings)):
            return FIT_CONTRACT
    if not text or len(text) > 4000:
        return None
    givens = _inputs(text)
    if not givens:
        return SETUP_CONTRACT
    if len(givens) > 24:
        return None
    if paired_lists(text, givens):
        return FIT_CONTRACT
    dims = sorted("" if g.dimension == "dimensionless" else g.dimension or "" for g in givens)
    if dimension_of("s") in dims and set(dims) <= {
        dimension_of("s"),
        dimension_of("m/s"),
        dimension_of("m/s²"),
    }:
        return (
            "Identify whether this is a time graph or a sound echo. For a motion graph, "
            'use {"draw":{"kind":"motion","graphs":["distance"],'
            '"stages":[{"speed":"<speed>","time":"<duration>"}]}} '
            "with the actual requested graph types and stages. "
            + MOTION_DRAW_CONTRACT
            + "\nOnly for sound travelling out and back, use "
            '{"draw":{"kind":"setup","system":"echo","roles":["speed","round_trip"]}} '
            'with the roles ordered as stated. Otherwise return {"draw":null}.'
        )
    if (
        dims == [dimension_of("m")] * 2
        or (len(dims) == 3 and dimension_of("m") in dims and dimension_of("s") in dims)
        or (dimension_of("V") in dims and dimension_of("Ω") in dims)
    ):
        return _prompt_for(givens) + PAIR_CONTRACT
    if dimension_of("V") in dims:
        return None
    if set(dims) == {dimension_of("m"), dimension_of("s")}:
        return _prompt_for(givens)
    return _compatible_setups(text, givens)


def _prompt_for(givens: list[Given]) -> str:
    inputs = ", ".join(f"{g.value:g} {g.unit}".strip() for g in givens)
    prefix = 'Return JSON {"draw": <block or null>}.'
    return f"{prefix}\n{SETUP_CONTRACT}\nMeasurements in input order: [{inputs}]."


def _orders(system: str, inputs: list[Given]) -> list[tuple[str, ...]]:
    return [roles for units in _LAYOUTS[system][1] for roles in role_orders(inputs, units)]


def _compatible_setups(text: str, givens: list[Given]) -> str | None:
    """Select a complete binding without asking the model to transcribe every role."""
    choices = []
    for system in _LAYOUTS:
        inputs = _with_counts(text, givens) if system == "string_mode" else givens
        for index, roles in enumerate(_orders(system, inputs), 1):
            bindings = ", ".join(
                f"{role}={g.value:g} {g.unit}".rstrip()
                for role, g in zip(roles, inputs, strict=True)
            )
            block = json.dumps(dict(kind="setup", system=system, choice=index))
            choices.append(f"[{bindings}] -> {block}")
    if not choices:
        return None
    return (
        _MEASURED + '\nReturn JSON {"draw": <block or null>}. If a configuration below matches '
        "the physics, copy its block exactly. Use only system and choice with kind setup. "
        "Respect every constraint. Do not infer a configuration from units alone.\n"
        + "\n".join(choices)
    )


def comparison_fences(descriptions: Sequence[str], question: str) -> list[str]:
    from app.modules.physics.fence import scene_fence

    if len(descriptions) != 1 or len(question) > 4000:
        return []
    source = plain_text(question)
    text = normalize_physics_numbers(source)
    try:
        setup = _Comparison.model_validate_json(descriptions[0])
    except ValidationError:
        readings = measurement_text(source)
        plot = lab_plot(descriptions[0], readings, _inputs(readings)) if readings else None
        return [plot] if plot else []
    if not text:
        return []
    pair = paired_lesson(setup.system, setup.roles, _inputs(text), text)
    if setup.reverse and not (setup.system == "networks" and setup.roles):
        pair = pair[::-1]
    return [scene_fence(scene.model_dump(mode="json", exclude_none=True)) for scene in pair]


def setup_scene(
    descriptions: Sequence[str], question: str
) -> SimulationBlockSpec | GraphBlockSpec | None:
    if len(descriptions) != 1 or len(question) > 4000:
        return None
    try:
        setup = _READ.validate_json(descriptions[0])
    except ValidationError:
        return None
    text = normalize_physics_numbers(plain_text(question))
    if not text:
        return None
    system = setup.system
    givens = _inputs(text)
    if system == "string_mode":
        givens = _with_counts(text, givens)
    if isinstance(setup, _Choice):
        if system not in _LAYOUTS:
            return None
        orders = _orders(system, givens)
        if setup.choice > len(orders):
            return None
        roles = list(orders[setup.choice - 1])
    else:
        roles = setup.roles
    if system == "lamps" and not roles:
        return lamp_network(text)
    if not givens and system == "motor":
        return motor(text, roles)
    if not roles and not givens and system == "press":
        return press({})
    if len(roles) != len(givens):
        return None
    if system == "position":
        return timed_path(roles, givens)
    if system in _LAYOUTS:
        render, layouts = _LAYOUTS[system]
        for units in layouts:
            if data := measurements(roles, givens, units):
                if system in {"horizontal_launch", "angled_launch"}:
                    gravity = launch_gravity(text, data.get("g"))
                    if gravity is None:
                        return None
                    data["g"] = gravity
                if system == "buoyancy" and "fluid" not in data:
                    if not names_only_water(text.lower(), separate_solid=True):
                        return None
                    data["fluid"] = WATER_DENSITY
                if system == "longitudinal":
                    sense = moving_sense(text, 0, len(text))
                    if sense is not None:
                        axis, sign = sense
                        if axis not in ("x", "left-right", "east-west"):
                            return None
                        data["direction"] = sign
                return render(data)
        return None
    if roles:
        return None
    if system in ("convection_left", "convection_right"):
        return convection(system == "convection_left")
    if system == "supported":
        return supported_body(text)
    model = {
        "coil": coil,
        "split_magnet": split_magnet,
        "matter": matter,
        "prism": prism,
    }.get(system)
    return model() if model else None
