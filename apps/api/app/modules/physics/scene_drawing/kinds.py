"""The scenes a reply may describe, each confirmed by the physics readers and drawn by the
builder its solver draws with.

Each kind names its parts (a launch speed, a slope's angle, two masses), the unit each is
in, the readings of the physics readers that read its setup (``reads``: the operations
``extract_physics_intent`` reads such a question as), and the reader's values it is drawn
from (``setup``). A scene is drawn from the reader's own reading of the question: its launch
height and direction, its collision's type, its media's order, its planet. The reply's
description only has to agree with it. A kind no reader confirms is not listed: a standing
wave (the reader does not tell a string from a pipe) is the asked read's own block, held
to the words (``standing``).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.solver import solve_physics
from app.modules.physics.solvers.si import to_si

logger = logging.getLogger(__name__)

Scenes = list[SimulationBlockSpec]
# The reader's values a scene is drawn from: parameter -> (value, unit).
Quantities = Mapping[str, tuple[float, str]]
Drawn = Callable[[Quantities], Scenes]


@dataclass(frozen=True)
class Part:
    """One value a scene takes: the reader's parameter ("" for a value the scene is checked
    with but does not draw, a lens's object height), a unit of its kind ("" for a pure
    number), and whether the scene can do without it."""

    param: str
    sample: str
    required: bool = True
    # A value the picture shows that no reading reads (how far a hanging mass is pulled down):
    # held to the question's words alone, and drawn from them (``describe._agreed``).
    words_only: bool = False
    # The words a stated length must be labelled by, as the readers label one ("stretches",
    # "pulled down"): described, it must be the length those words name; undescribed, a
    # reading's value for it is not drawn, since a reader takes any length for it ("pulled
    # down 4 cm" read as the weight's stretch; review of #3127, round 2).
    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class SceneKind:
    parts: Mapping[str, Part]
    draw: Drawn
    # The readings of the question that read this setup (``extract_physics_intent``'s ops).
    reads: frozenset[str]
    # The reader's parameters the scene is drawn from.
    setup: tuple[str, ...]
    # The stated quantities the scene may leave aside, one each (a slope's length, a bob's
    # mass): any other one the parts do not use is another situation, and nothing is drawn.
    tolerates: tuple[str, ...] = ()
    # Parts that name the same bodies in either order (an Atwood machine's two masses).
    unordered: tuple[str, ...] = ()
    # The question a picture of this setup answers (or several, one per line, tried in turn).
    # A request to see a setup asks for no quantity ("Animate a projectile launched at
    # 25 m/s at 60°"), and the readers read a setup only by what it asks; read with this
    # question after it, the user's setup is read as its solve would read it (``describe``).
    # "" for a setup no such question reads.
    ask: str = ""
    # A reading whose op says what the setup's flag would (op, flag): a diverging lens's own
    # image-distance reading carries no "diverging" flag, its op says it.
    marks: tuple[tuple[str, str], ...] = ()
    # The setup is its stated values alone, so its statement may be read without the
    # sentences that ask (``describe._setup_sentences``): a word in an asking sentence ("on
    # Jupiter", "with air drag") changes no such scene. False for a scene a stated world or
    # condition changes, which is read only as the student wrote it.
    values_alone: bool = False


def _solved(kind: str, op: str, *, shown: bool = False, setup: str | None = None) -> Drawn:
    """The scene the solver for ``op`` draws from the reader's values, or none when it
    draws none (a value it cannot use, a situation it does not take). ``shown``: a solve
    that draws its motion only when the question asks to see it (a body moving along a line)
    is asked."""

    def draw(values: Quantities) -> Scenes:
        try:
            intent = PhysicsIntent.model_validate(
                {
                    "kind": kind,
                    "operation": "solve",
                    "physics_op": op,
                    "physics_params": {name: value for name, (value, _unit) in values.items()},
                    "physics_units": {name: unit for name, (_value, unit) in values.items()},
                    "shown": shown,
                    "scene_setup": setup,
                }
            )
            return list(solve_physics(intent).simulation_specs)
        except Exception as exc:  # A scene that cannot be drawn is no picture.
            logger.info("described scene not drawn op=%s (%s)", op, type(exc).__name__)
            return []

    return draw


def _fall(values: Quantities) -> Scenes:
    op = "position" if "t" in values else "time_to_ground"
    return _solved("kinematics", op)(values)


def _banked(values: Quantities) -> Scenes:
    """A car on a banked curve, seen from behind, at the bank angle the reader read: the
    rig ``force_pictures`` draws for a request to see its forces."""
    from app.modules.physics.force_rigs import banked_curve_picture

    value, unit = values["angle"]
    rad = to_si(value, unit, expected_key="angle")
    picture = banked_curve_picture(round(math.degrees(rad), 6)) if 0 < rad < math.pi / 2 else None
    return [picture[0]] if picture is not None else []


def _concave_mirror(values: Quantities) -> Scenes:
    """The mirror's image as its solve draws it: the reader's values with the mirror flag,
    which an image-height reading leaves out (its guard holds the words to one concave
    mirror)."""
    return _solved("optics", "image_distance")({**values, "mirror": (1.0, "")})


def _lens(values: Quantities) -> Scenes:
    """The lens's image as its solve draws it: a diverging lens's by the reading that holds
    its flag (``image_place_and_size``), a converging one's by its image distance."""
    if values.get("diverging", (0.0, ""))[0] == 1.0:
        # A diverging lens's focal length "whichever sign" it is written with (-15 cm or
        # 15 cm): the lens type says which way it bends, as the solve's ``abs(f)`` does
        # (review of #3120, round 2: "-15 cm" drew nothing).
        focal, unit = values["focal"]
        return _solved("optics", "image_place_and_size")({**values, "focal": (abs(focal), unit)})
    return _solved("optics", "image_distance")(
        {name: value for name, value in values.items() if name != "diverging"}
    )


def _hanging_spring(values: Quantities) -> Scenes:
    """A mass bobbing on a spring it hangs from, by the oscillation's solve: the stiffness
    stated, or the one its weight's stretch gives by the catalog's own law (k = mg/x)."""
    drawn = dict(values)
    if "k" not in drawn:
        law = {name: values[name] for name in ("m", "g", "x") if name in values}
        stiffness = _law_value("spring", "spring_constant_hanging", law)
        if stiffness is None:
            return []
        drawn["k"] = (stiffness, "N/m")
    period: dict[str, tuple[float, str]] = {
        name: drawn[name] for name in ("m", "k", "amplitude") if name in drawn
    }
    if "m" not in period:
        return []
    return _solved("spring", "shm_period", setup="hanging_spring")(period)


def _law_value(kind: str, op: str, values: Quantities) -> float | None:
    """The value ``op``'s own solve works out from ``values``, in SI; None when it works out
    none."""
    try:
        intent = PhysicsIntent.model_validate(
            {
                "kind": kind,
                "operation": "solve",
                "physics_op": op,
                "physics_params": {name: value for name, (value, _unit) in values.items()},
                "physics_units": {name: unit for name, (_value, unit) in values.items()},
            }
        )
        quantities = solve_physics(intent).quantities
    except Exception as exc:  # A value that cannot be worked out is no picture.
        logger.info("described scene: %s not worked out (%s)", op, type(exc).__name__)
        return None
    return quantities[0].value if quantities else None


def _table_pulley(values: Quantities) -> Scenes:
    """A block on a level table pulled over a pulley at its edge by a hanging mass: the rig
    ``force_pictures`` draws for a request to see its forces, each body labelled with the
    mass the reader read for it."""
    from app.modules.physics.force_rigs import table_pulley_picture

    block, hanging = (to_si(*values[param], expected_key=param) for param in ("m1", "m2"))
    return [table_pulley_picture(friction=False, masses=(block, hanging))]


_SPEED, _ANGLE, _LENGTH, _MASS = "m/s", "°", "m", "kg"
_G = Part("g", "m/s^2", required=False)
# How far a hanging mass's weight stretches its spring, and how far it is pulled to swing.
_STRETCH_WORDS = ("stretch", "extend", "extension", "elongat")
_SWING_WORDS = ("amplitude", "pull", "displace", "push", "lift", "raise")
# The readings of a lens's or a concave mirror's image: where it is, and how tall. Each
# carries the focal length and the object's distance the picture is drawn from (a mirror's
# image height without the reader's mirror flag, which its scene sets itself).
_IMAGED = frozenset({"image_distance", "image_place_and_size", "image_height"})
_LAUNCHED = frozenset(
    {"range", "max_height", "time_of_flight", "impact_speed", "projectile_time_to_peak"}
)

SCENES: dict[str, SceneKind] = {
    "free_fall": SceneKind(
        {"height": Part("h0", _LENGTH), "g": _G},
        _fall,
        reads=frozenset({"time_to_ground", "position", "velocity", "speed"}),
        ask="How long until it hits the ground?",
        setup=("h0", "v0", "g", "t"),
    ),
    "projectile": SceneKind(
        {
            "speed": Part("v0", _SPEED),
            # Left out only for a launch the question says is horizontal (the reader's 0°).
            "angle": Part("angle", _ANGLE, required=False),
            "height": Part("h0", _LENGTH, required=False),
            "g": _G,
        },
        _solved("projectile", "time_of_flight"),
        reads=_LAUNCHED,
        ask="What is its time of flight?",
        setup=("v0", "angle", "h0", "g"),
        tolerates=(_MASS,),
    ),
    "incline": SceneKind(
        {
            "angle": Part("angle", _ANGLE),
            "friction": Part("mu", ""),
            "mass": Part("m", _MASS, required=False),
            "g": _G,
        },
        _solved("friction", "incline_acceleration"),
        reads=frozenset({"incline_acceleration"}),
        ask="What is its acceleration?",
        setup=("angle", "mu", "m", "g", "motion_sign"),
        tolerates=(_LENGTH,),
    ),
    "atwood": SceneKind(
        {"mass1": Part("m1", _MASS), "mass2": Part("m2", _MASS), "g": _G},
        _solved("force", "atwood"),
        reads=frozenset({"atwood"}),
        ask="What is the acceleration of the masses?",
        setup=("m1", "m2", "g"),
        tolerates=(_LENGTH,),
        unordered=("mass1", "mass2"),
    ),
    "collision": SceneKind(
        {
            "mass1": Part("m1", _MASS),
            "speed1": Part("v1", _SPEED),
            "mass2": Part("m2", _MASS),
            "speed2": Part("v2", _SPEED, required=False),
        },
        _solved("momentum", "final_velocity"),
        reads=frozenset({"final_velocity"}),
        ask="What is the velocity after the collision?",
        setup=("m1", "v1", "m2", "v2", "elastic"),
    ),
    "pendulum": SceneKind(
        {"length": Part("L", _LENGTH), "g": _G},
        _solved("spring", "pendulum_period"),
        reads=frozenset({"pendulum_period", "pendulum_frequency", "pendulum_bottom_speed"}),
        ask="What is its period?",
        setup=("L", "g"),
        tolerates=(_MASS, _ANGLE),
    ),
    "orbit": SceneKind(
        {
            "altitude": Part("altitude", "km"),
            "planet_mass": Part("M", _MASS, required=False),
            "planet_radius": Part("radius_body", "km", required=False),
        },
        # The planet's mass and radius are the reader's: stated, or the body it names.
        _solved("gravitation", "orbital_velocity"),
        reads=frozenset({"orbital_velocity", "kepler_period_altitude"}),
        setup=("altitude", "M", "radius_body"),
        tolerates=(_MASS,),
    ),
    "refraction": SceneKind(
        {
            "angle": Part("angle", _ANGLE),
            "index": Part("n2", ""),
            "index_from": Part("n1", "", required=False),
        },
        _solved("optics", "snell_refraction_angle"),
        reads=frozenset({"snell_refraction_angle"}),
        setup=("n1", "n2", "angle", "from_surface"),
        tolerates=(_LENGTH,),
    ),
    "lens": SceneKind(
        {
            "focal_length": Part("focal", _LENGTH),
            "object_distance": Part("d_obj", _LENGTH),
            "object_height": Part("", _LENGTH, required=False),
        },
        _lens,
        reads=_IMAGED | {"diverging_lens_image_distance"},
        ask="Where is the image formed?",
        setup=("focal", "d_obj", "diverging"),
        marks=(("diverging_lens_image_distance", "diverging"),),
    ),
    "concave_mirror": SceneKind(
        {
            "focal_length": Part("focal", _LENGTH),
            "object_distance": Part("d_obj", _LENGTH),
            "object_height": Part("", _LENGTH, required=False),
        },
        _concave_mirror,
        reads=_IMAGED,
        ask="Where is the image formed?",
        setup=("focal", "d_obj"),
    ),
    "table_pulley": SceneKind(
        # The block on the table first, then the mass hanging from the rope: not unordered.
        {"mass1": Part("m1", _MASS), "mass2": Part("m2", _MASS), "g": _G},
        _table_pulley,
        reads=frozenset({"table_pulley"}),
        ask="What is the acceleration of the blocks?",
        setup=("m1", "m2"),
        tolerates=(_LENGTH,),
    ),
    # Two bodies a stated distance apart moving toward each other on one line, each at a
    # steady speed, walked to where they meet: "two cars start 500 m apart and drive toward
    # each other at 20 m/s and 30 m/s" then "draw it" drew nothing (physics round,
    # 2026-12-17, T1 #8). The meeting solve's own line scene.
    "meeting": SceneKind(
        {
            "distance": Part("d", _LENGTH),
            "speed1": Part("v1", _SPEED),
            "speed2": Part("v2", _SPEED),
        },
        _solved("kinematics", "meeting_time", shown=True),
        reads=frozenset({"meeting_time"}),
        ask="When do they meet?",
        setup=("d", "v1", "v2"),
        unordered=("speed1", "speed2"),
        values_alone=True,
    ),
    # A mass hanging from a spring, bobbing below its support: "a spring stretches 4 cm when a
    # 200 g mass hangs from it" then "animate it" drew nothing (physics round, 2026-12-17,
    # T8 #3). The stiffness stated, or its weight's stretch.
    "hanging_spring": SceneKind(
        {
            "mass": Part("m", _MASS),
            "stretch": Part("x", _LENGTH, required=False, labels=_STRETCH_WORDS),
            "spring_constant": Part("k", "N/m", required=False),
            "amplitude": Part(
                "amplitude", _LENGTH, required=False, words_only=True, labels=_SWING_WORDS
            ),
            "g": _G,
        },
        _hanging_spring,
        reads=frozenset({"spring_constant_hanging", "shm_period", "shm_frequency"}),
        # By its stretch, or by the stiffness stated (review of #3127).
        ask="What is the spring constant?\nWhat is the period?",
        setup=("m", "x", "k", "amplitude", "g"),
    ),
    "horizontal_spring": SceneKind(
        {
            "mass": Part("m", _MASS),
            "spring_constant": Part("k", "N/m"),
            "amplitude": Part(
                "amplitude",
                _LENGTH,
                required=False,
                words_only=True,
                labels=(*_SWING_WORDS, *_STRETCH_WORDS, "compress"),
            ),
            "g": _G,
        },
        _solved("spring", "shm_period"),
        reads=frozenset({"shm_period", "shm_frequency"}),
        ask="What is the period?",
        setup=("m", "k", "amplitude", "g"),
        values_alone=True,
    ),
    "banked_curve": SceneKind(
        {"angle": Part("angle", _ANGLE), "g": _G},
        _banked,
        reads=frozenset({"banked_speed"}),
        setup=("angle",),
        tolerates=(_LENGTH, _MASS, _SPEED, ""),
    ),
}
