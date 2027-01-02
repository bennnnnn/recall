"""Electrostatics and magnetism solvers: Coulomb's law, magnetic force, flux, solenoids
and motional emf.
"""

from __future__ import annotations

import math

from app.modules.physics.constants import COULOMB_K, MU_0, stated
from app.modules.physics.display import given_number, latex_given, plain_number
from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.schemas.simulation import ARROW_LABEL_MAX, SimulationBody, SimulationVector
from app.modules.physics.solvers.arithmetic import latex_num
from app.modules.physics.solvers.by_operation import OperationSolver, solve_by_operation
from app.modules.physics.solvers.circular import orbit_scene
from app.modules.physics.solvers.field_scenes import charges_scene
from app.modules.physics.solvers.results import PhysicsResult, QuantityResult
from app.modules.physics.solvers.wire_field import wire_field_scene
from app.services.solving import SolveServiceError


def _angle_label(intent: PhysicsIntent) -> str:
    raw = (intent.physics_params or {}).get("angle", 0.0)
    unit = (intent.physics_units or {}).get("angle", "deg")
    if unit in {"rad", "radian", "radians"}:
        return f"{raw:g}"
    return rf"{raw:g}^\circ"


def solve_magnetism(intent: PhysicsIntent) -> PhysicsResult:
    return solve_by_operation(intent, _OPERATIONS, "magnetism")


def _electric_field(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    if p["r"] <= 0:
        raise SolveServiceError("distance from the point charge must be positive")
    value = stated(COULOMB_K) * abs(p["Q"]) / p["r"] ** 2
    return PhysicsResult(
        answer=(
            rf"E = k_e\frac{{\lvert Q\rvert}}{{r^2}} = {stated(COULOMB_K):.7g} \cdot "
            rf"\frac{{\lvert {p['Q']:g}\rvert}}{{{p['r']:g}^2}} "
            rf"\approx {value:.4g} \text{{ N/C}}"
        ),
        formulas=(r"E = k_e\frac{\lvert Q\rvert}{r^2}",),
        substitutions=(
            rf"E = {stated(COULOMB_K):.7g} \cdot \frac{{\lvert {p['Q']:g}\rvert}}{{{p['r']:g}^2}}",
        ),
        quantities=(QuantityResult("", value, "N/C"),),
    )


def _electric_potential(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    if p["r"] <= 0:
        raise SolveServiceError("distance from the point charge must be positive")
    value = stated(COULOMB_K) * p["Q"] / p["r"]
    return PhysicsResult(
        answer=(
            rf"V = k_e\frac{{Q}}{{r}} = {stated(COULOMB_K):.7g} \cdot "
            rf"\frac{{{p['Q']:g}}}{{{p['r']:g}}} \approx {value:.4g} \text{{ V}}"
        ),
        formulas=(r"V = k_e\frac{Q}{r}",),
        substitutions=(rf"V = {stated(COULOMB_K):.7g} \cdot \frac{{{p['Q']:g}}}{{{p['r']:g}}}",),
        quantities=(QuantityResult("", value, "V"),),
    )


def _electric_potential_energy(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    if p["r"] <= 0:
        raise SolveServiceError("charge separation must be positive")
    value = stated(COULOMB_K) * p["q1"] * p["q2"] / p["r"]
    return PhysicsResult(
        answer=(
            rf"U = k_e\frac{{q_1q_2}}{{r}} = {stated(COULOMB_K):.7g} \cdot "
            rf"\frac{{{p['q1']:g} \cdot {p['q2']:g}}}{{{p['r']:g}}} "
            rf"\approx {value:.4g} \text{{ J}}"
        ),
        formulas=(r"U = k_e\frac{q_1q_2}{r}",),
        substitutions=(
            rf"U = {stated(COULOMB_K):.7g} \cdot \frac{{{p['q1']:g}"
            rf" \cdot {p['q2']:g}}}{{{p['r']:g}}}",
        ),
        quantities=(QuantityResult("", value, "J"),),
    )


def _charged_particle_radius(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    denominator = abs(p["Q"]) * p["b_field"]
    if p["m"] <= 0 or p["v"] < 0 or denominator <= 0:
        raise SolveServiceError("magnetic radius needs positive mass, charge, and field")
    value = p["m"] * p["v"] / denominator
    return PhysicsResult(
        answer=(
            rf"r = \frac{{mv}}{{\lvert q\rvert B}} = "
            rf"\frac{{{p['m']:g} \cdot {p['v']:g}}}"
            rf"{{{abs(p['Q']):g} \cdot {p['b_field']:g}}} "
            rf"\approx {value:.4g} \text{{ m}}"
        ),
        formulas=(r"r = \frac{mv}{\lvert q\rvert B}",),
        substitutions=(
            rf"r = \frac{{{p['m']:g} \cdot {p['v']:g}}}{{{abs(p['Q']):g} \cdot "
            rf"{p['b_field']:g}}}",
        ),
        quantities=(QuantityResult("", value, "m"),),
        simulation_specs=_circling(intent, p, value),
    )


def _circling(
    intent: PhysicsIntent, p: dict[str, float], radius: float
) -> list[SimulationBlockSpec]:
    """The charge going round its circle, turning the way the field and its sign make it
    (``page_sense.turning``); the field pulls it toward the centre. None when the words give
    no sense, or a charge at rest has no circle: a picture never costs the checked radius
    (review of #3126)."""
    if intent.scene_setup not in {"turns_clockwise", "turns_anticlockwise"} or radius <= 0:
        return []
    shown = given_number(p["v"])
    field = given_number(p["b_field"])
    speed = f"v = {shown} m/s"
    return [
        orbit_scene(
            radius,
            arrow_labels={
                **({"velocity": speed} if len(speed) <= ARROW_LABEL_MAX else {}),
                "centripetal": "F = qvB",
            },
            clockwise=intent.scene_setup == "turns_clockwise",
            alt=(
                f"A charge at {shown} m/s in a {field} T field goes round a circle of radius "
                f"{given_number(radius)} m, the magnetic force pulling it toward the centre."
            ),
        )
    ]


def _motional_emf(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    value = p["b_field"] * p["wire_L"] * p["v"]
    return PhysicsResult(
        answer=(
            rf"\mathcal{{E}} = BLv = {p['b_field']:g} \cdot {p['wire_L']:g} "
            rf"\cdot {p['v']:g} \approx {value:.4g} \text{{ V}}"
        ),
        formulas=(r"\mathcal{E} = BLv",),
        substitutions=(
            rf"\mathcal{{E}} = {p['b_field']:g} \cdot {p['wire_L']:g} \cdot {p['v']:g}",
        ),
        quantities=(QuantityResult("", value, "V"),),
    )


def _magnetic_field_wire(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    if p["r"] <= 0:
        raise SolveServiceError("distance from the wire must be positive")
    value = stated(MU_0) * p["I"] / (2 * math.pi * p["r"])
    return PhysicsResult(
        answer=(
            rf"B = \frac{{\mu_0 I}}{{2\pi r}} = "
            rf"\frac{{{stated(MU_0):.7g} \cdot {p['I']:g}}}{{2\pi \cdot {p['r']:g}}} "
            rf"\approx {value:.4g} \text{{ T}}"
        ),
        formulas=(r"B = \frac{\mu_0 I}{2\pi r}",),
        substitutions=(
            rf"B = \frac{{{stated(MU_0):.7g} \cdot {p['I']:g}}}{{2\pi \cdot {p['r']:g}}}",
        ),
        quantities=(QuantityResult("", value, "T"),),
        simulation_specs=_round_the_wire(intent, p, value),
    )


def _round_the_wire(
    intent: PhysicsIntent, p: dict[str, float], field: float
) -> list[SimulationBlockSpec]:
    """The wire's field picture, its current the way the question runs it
    (``page_sense.running``); none when that is unclear, nor for no current or a negative
    one, whose sense its sign turns round: a picture never costs the checked field (review
    of #3126)."""
    if intent.scene_setup not in {"current_out_of_page", "current_into_page"} or p["I"] <= 0:
        return []
    out_of_page = intent.scene_setup == "current_out_of_page"
    given = intent.physics_params or {}
    units = intent.physics_units or {}
    current = f"{given_number(given['I'])} {units.get('I') or 'A'}"
    distance = f"{given_number(given['r'])} {units.get('r') or 'm'}"
    label = f"I = {current}"
    way = "out of the page" if out_of_page else "into the page"
    turns = "anticlockwise" if out_of_page else "clockwise"
    return [
        wire_field_scene(
            out_of_page,
            label,
            (
                f"The magnetic field round a wire carrying {current} {way}: circles round the "
                f"wire, turning {turns} by the right-hand rule, farther apart farther out; "
                f"{distance} away it is {given_number(field)} T."
            ),
        )
    ]


def _electric_force(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    separation = p["r"]
    if separation <= 0:
        raise SolveServiceError("charge separation must be positive")
    # A constant the question states is the one its answer uses: k = 9.0e9, not 8.99e9.
    constant = p.get("k_coulomb", stated(COULOMB_K))
    value = constant * abs(p["q1"] * p["q2"]) / separation**2
    return PhysicsResult(
        answer=(
            rf"F_e = k_e \frac{{\lvert q_1q_2\rvert}}{{r^2}} = "
            rf"{latex_given(constant)} \cdot "
            rf"\frac{{\lvert {latex_given(p['q1'])} \cdot "
            rf"{latex_given(p['q2'])}"
            rf"\rvert}}{{{latex_num(separation, square=True)}}} "
            rf"\approx {value:.4g} \text{{ N}}"
        ),
        formulas=(r"F_e = k_e \frac{\lvert q_1q_2\rvert}{r^2}",),
        substitutions=(
            rf"F_e = {latex_given(constant)} \cdot \frac{{\lvert "
            rf"{latex_given(p['q1'])} \cdot {latex_given(p['q2'])}"
            rf"\rvert}}{{{latex_num(separation, square=True)}}}",
        ),
        quantities=(QuantityResult("", value, "N"),),
        simulation_specs=[_charges(intent, value)],
    )


def _charges(intent: PhysicsIntent, force: float) -> SimulationBlockSpec:
    """The two charges as the question wrote them: their own units and signs."""
    given = intent.physics_params or {}
    units = intent.physics_units or {}
    return charges_scene(
        (given["q1"], units.get("q1") or "C"),
        (given["q2"], units.get("q2") or "C"),
        (given["r"], units.get("r") or "m"),
        force,
    )


_IN_PLANE = {"+x": (1, 0), "-x": (-1, 0), "+y": (0, 1), "-y": (0, -1)}
_DIRECTION = {(1, 0): "to the right", (-1, 0): "to the left", (0, 1): "up", (0, -1): "down"}
# On the card, away from the picture, "down" reads as toward the ground.
_ON_THE_PAGE = {
    **_DIRECTION,
    (0, 1): "toward the top of the page",
    (0, -1): "toward the bottom of the page",
}


def _magnetic_force_scene(
    intent: PhysicsIntent, p: dict[str, float], force: float
) -> list[SimulationBlockSpec]:
    """For a normal current, z cross (x,y) = (-y,x). Swap the order for a normal field."""
    normal = intent.scene_setup
    if normal not in {
        "current_out_of_page",
        "current_into_page",
        "field_out_of_page",
        "field_into_page",
    }:
        return []
    if intent.magnetic_plane_axis is None:
        return []
    if not math.isclose(p.get("angle", math.pi / 2), math.pi / 2):
        return []
    if intent.physics_op == "magnetic_force_charge":
        if intent.particle_sign is None or p["v"] <= 0 or normal.startswith("current_"):
            return []
        polarity = intent.particle_sign
        carrier = f"v = {given_number(p['v'])} m/s"
    else:
        if min(p["I"], p["wire_L"]) <= 0:
            return []
        polarity = 1
        carrier = f"I = {given_number(p['I'])} A"
    if min(p["b_field"], force) <= 0:
        return []
    out = normal.endswith("out_of_page")
    current_normal = normal.startswith("current_")
    sign = 1 if out == current_normal else -1
    x, y = _IN_PLANE[intent.magnetic_plane_axis]
    fx, fy = -polarity * sign * y, polarity * sign * x
    field = f"B = {given_number(p['b_field'])} T"
    centre, arrow = (carrier, field) if current_normal else (field, carrier)
    result = f"F = {plain_number(force)} N"
    if max(len(carrier), len(field), len(result)) > ARROW_LABEL_MAX:
        return []
    return [
        SimulationBlockSpec(
            type="free_body",
            title="Magnetic Field",
            title_key="magnetic_field",
            x_min=-2,
            x_max=2,
            y_min=-1.6,
            y_max=1.6,
            bodies=[
                SimulationBody(
                    path=[[0, 0], [0, 0]],
                    radius=0.13,
                    label=f"{'⊙' if out else '⊗'} {centre}",
                )
            ],
            vectors=[
                SimulationVector(anchor=[0.13 * x, 0.13 * y], dx=x, dy=y, label=arrow, stage=0),
                SimulationVector(
                    anchor=[fx * 0.13, fy * 0.13],
                    dx=fx,
                    dy=fy,
                    label=result,
                    role="result",
                    stage=1,
                ),
            ],
            alt=(
                f"{centre} {'out of' if out else 'into'} the page. "
                f"With {arrow} {_DIRECTION[x, y]}, {result} acts {_DIRECTION[fx, fy]}."
            ),
        )
    ]


def _transverse_fraction(angle: float) -> float:
    """Parallel and antiparallel directions have exactly zero transverse component."""
    return 0.0 if angle % math.pi == 0 else abs(math.sin(angle))


def _magnetic_force_wire(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    value = p["b_field"] * p["I"] * p["wire_L"]
    if "angle" in p:
        value *= _transverse_fraction(p["angle"])
        return PhysicsResult(
            answer=(
                rf"F = BIL\sin\theta = {p['b_field']:g} \cdot {p['I']:g} \cdot "
                rf"{p['wire_L']:g} \cdot \sin({_angle_label(intent)}) "
                rf"\approx {value:.4g} \text{{ N}}"
            ),
            formulas=(r"F = BIL\sin\theta",),
            substitutions=(
                rf"F = {p['b_field']:g} \cdot {p['I']:g} \cdot {p['wire_L']:g} \cdot "
                rf"\sin({_angle_label(intent)})",
            ),
            quantities=(QuantityResult("", value, "N"),),
            simulation_specs=_magnetic_force_scene(intent, p, value),
        )
    return PhysicsResult(
        answer=(
            rf"F = BIL = {p['b_field']:g} \cdot {p['I']:g} \cdot {p['wire_L']:g} "
            rf"\approx {value:.2f} \text{{ N}}"
        ),
        formulas=(r"F = BIL",),
        substitutions=(rf"F = {p['b_field']:g} \cdot {p['I']:g} \cdot {p['wire_L']:g}",),
        quantities=(QuantityResult("", value, "N"),),
        simulation_specs=_magnetic_force_scene(intent, p, value),
    )


def _magnetic_force_charge(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    # A sign on q or on v changes the vector's direction, never its magnitude.
    speed = abs(p["v"])
    value = abs(p["Q"]) * speed * p["b_field"]
    formula = r"F = \lvert q\rvert vB"
    product = rf"\lvert {latex_given(p['Q'])}\rvert \cdot {speed:g} \cdot {p['b_field']:g}"
    detail: str | None = "field perpendicular to the motion"
    if "angle" in p:
        value *= _transverse_fraction(p["angle"])
        formula += r"\sin\theta"
        product += rf" \cdot \sin({_angle_label(intent)})"
        detail = None
    scenes = _magnetic_force_scene(intent, p, value)
    if scenes:
        arrow = scenes[0].vectors[-1]
        detail = _ON_THE_PAGE[int(arrow.dx), int(arrow.dy)]
    return PhysicsResult(
        answer=rf"{formula} = {product} \approx {value:.4g} \text{{ N}}",
        formulas=(formula,),
        substitutions=(rf"F = {product}",),
        quantities=(QuantityResult("", value, "N", detail=detail),),
        simulation_specs=scenes,
    )


def _magnetic_flux(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    value = p["b_field"] * p["area"]
    if "angle" in p:
        value *= math.cos(p["angle"])
        return PhysicsResult(
            answer=(
                rf"\Phi = BA\cos\theta = {p['b_field']:g} \cdot {p['area']:g} "
                rf"\cdot \cos({_angle_label(intent)}) \approx {value:.4g} \text{{ Wb}}"
            ),
            formulas=(r"\Phi = BA\cos\theta",),
            substitutions=(
                rf"\Phi = {p['b_field']:g} \cdot {p['area']:g} \cdot "
                rf"\cos({_angle_label(intent)})",
            ),
            quantities=(QuantityResult("", value, "Wb"),),
        )
    return PhysicsResult(
        answer=(
            rf"\Phi = BA = {p['b_field']:g} \cdot {p['area']:g} "
            rf"\approx {value:.4g} \text{{ Wb}}"
        ),
        formulas=(r"\Phi = BA",),
        substitutions=(rf"\Phi = {p['b_field']:g} \cdot {p['area']:g}",),
        quantities=(QuantityResult("", value, "Wb"),),
    )


_OPERATIONS: dict[str, OperationSolver] = {
    "electric_field": _electric_field,
    "electric_potential": _electric_potential,
    "electric_potential_energy": _electric_potential_energy,
    "charged_particle_radius": _charged_particle_radius,
    "motional_emf": _motional_emf,
    "magnetic_field_wire": _magnetic_field_wire,
    "electric_force": _electric_force,
    "magnetic_force_wire": _magnetic_force_wire,
    "magnetic_force_charge": _magnetic_force_charge,
    "magnetic_flux": _magnetic_flux,
}
