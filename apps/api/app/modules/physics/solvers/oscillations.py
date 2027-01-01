"""Oscillation solvers: F = kx, U = kx^2/2, T = 2 pi sqrt(m/k), and the pendulum's
T = 2 pi sqrt(L/g), which is the same oscillation and so lives here.
"""

from __future__ import annotations

import math

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.display import GIVEN_FIGURES, given_number, plain_number
from app.modules.physics.graph_labels import SPOKEN, SYMBOLS, TIME, axis_label, graph_title
from app.modules.physics.schemas import (
    PhysicsIntent,
    SimulationAngle,
    SimulationBlockSpec,
    SimulationBody,
    SimulationTether,
    SimulationVector,
)
from app.modules.physics.solvers.results import PhysicsResult, QuantityResult
from app.modules.physics.solvers.si import gravity_of, params_in_si
from app.services.solving import SolveServiceError

_SAMPLES = 100
# Include each turning point and the shared endpoint of both cycles.
_CYCLE_STEPS = 48


def _displacement_samples(t_period: float, amplitude: float) -> list[list[float]]:
    """Two periods of x(t) = A cos(2πt/T), uniform in time."""
    return [
        [
            t_period * (i / _CYCLE_STEPS),
            amplitude * math.cos(math.tau * (i % _CYCLE_STEPS) / _CYCLE_STEPS),
        ]
        for i in range(2 * _CYCLE_STEPS + 1)
    ]


def _spring_scene(
    samples: list[list[float]],
    amplitude: float,
    *,
    stated: bool,
    period: float,
    parameters: dict[str, float],
    hanging: bool = False,
) -> SimulationBlockSpec:
    """The mass walks the same displacement the graph plotted.

    The graph's y column is position. The scene uses that column as x and
    holds y, so a frame cannot sit somewhere the curve is not. The wall is
    one amplitude left of the leftmost sample: close enough to read as a
    spring, far enough that the coil never collapses onto the mass.

    An unstated amplitude is drawn at a display size, as the incline's slope
    is: the motion's shape is real, and no number is written on the swing.

    The mass walks one oscillation, as the pendulum swings one, and the phone loops it: the
    graph's two periods walked made "Animate one oscillation" go back and forth twice before
    it began again (QA, 2026-12-17).
    """
    xs = [point[1] for point in samples[: _CYCLE_STEPS + 1]]
    if hanging:
        scene = _hanging_scene(xs, amplitude, stated=stated, period=period)
    else:
        scene = _horizontal_scene(xs, amplitude, stated=stated, period=period)
    # The mobile title key overrides dynamic text. Only replace it when the
    # solver knows the stiffness. A period by itself determines neither label.
    labels = []
    if "k" in parameters:
        scene.title = f"k = {given_number(parameters['k'])} N/m"
        scene.title_key = None
        labels.append(scene.title)
    if "m" in parameters:
        label = f"m = {given_number(parameters['m'])} kg"
        scene.bodies[0].label = label
        labels.append(label)
    if labels:
        scene.alt = f"{scene.alt} {', '.join(labels)}."
    return scene


def _horizontal_scene(
    xs: list[float], amplitude: float, *, stated: bool, period: float
) -> SimulationBlockSpec:
    # The box and its clearance scale together, including sub-centimetre swings.
    radius = amplitude * 0.16
    wall = min(xs) - amplitude
    pad = amplitude * 0.45
    shown = plain_number(period)
    swing = f" {plain_number(amplitude, GIVEN_FIGURES)} m either side," if stated else ""
    return SimulationBlockSpec(
        type="spring",
        title_key="spring",
        bodies=[
            SimulationBody(
                path=[[x, radius] for x in xs],
                radius=radius,
                shape="box",
            )
        ],
        x_min=wall - pad,
        x_max=max(xs) + pad,
        y_min=0.0,
        y_max=max(amplitude, radius * 4),
        ground=True,
        anchor=[wall, radius],
        alt=f"A mass on a spring sliding{swing} back and forth every {shown} s.",
    )


def _hanging_scene(
    xs: list[float], amplitude: float, *, stated: bool, period: float
) -> SimulationBlockSpec:
    """A mass hanging from a spring fixed above it, bobbing up and down about where it hangs
    at rest: the displacement downward, from the lowest point it is released at. "a spring
    stretches 4 cm when a 200 g mass hangs from it … pulled down and released" was drawn
    sliding on a floor, or not at all (physics round, 2026-12-17, T8 #3). The spring's
    length at rest is a display size, as an unstated amplitude is."""
    # Every size is the swing's, so the box never rises to its support (review of #3127).
    rest = amplitude * 3
    radius = amplitude * 0.3
    path = [[0.0, -(rest + x)] for x in xs]
    lowest = min(y for _, y in path)
    swing = (
        f" {plain_number(amplitude, GIVEN_FIGURES)} m above and below where it hangs at rest,"
        if stated
        else " up and down"
    )
    return SimulationBlockSpec(
        type="spring",
        title_key="spring",
        bodies=[SimulationBody(path=path, radius=radius, shape="box")],
        x_min=-rest * 0.9,
        x_max=rest * 0.9,
        y_min=lowest - radius * 2 - amplitude * 0.4,
        y_max=amplitude * 0.4,
        ground=False,
        anchor=[0.0, 0.0],
        alt=f"A mass hanging on a spring bobs{swing} once every {plain_number(period)} s.",
    )


def _pendulum_scene(
    length: float, period: float, *, length_given: bool = True
) -> SimulationBlockSpec:
    """A bob on its string, swinging through one period.

    The amplitude is a display choice (15°): the period of a small swing does
    not depend on it, and no number is written on the arc.
    """
    swing = math.radians(15)
    path = []
    for index in range(_SAMPLES):
        angle = swing * math.cos(2 * math.pi * index / (_SAMPLES - 1))
        path.append([round(length * math.sin(angle), 6), round(-length * math.cos(angle), 6)])
    reach = length * math.sin(swing)
    # A length the solve worked out is written as its card writes it.
    shown = plain_number(length, GIVEN_FIGURES) if length_given else plain_number(length)
    return SimulationBlockSpec(
        type="pendulum",
        title="Pendulum",
        title_key="pendulum",
        bodies=[SimulationBody(path=path, radius=length * 0.06)],
        tethers=[SimulationTether(anchor=[0.0, 0.0], body=0)],
        angles=[SimulationAngle(vertex=[0.0, 0.0], start_deg=-90.0, end_deg=-75.0, label="θ")],
        # The renderer's radial arrow follows the bob toward the fixed pivot.
        # It gives the direction of tension, not the magnitude of the net force.
        centre=[0.0, 0.0],
        arrows=["velocity", "gravity", "centripetal"],
        # "T" is the period the working beside it solves.
        arrow_labels={"velocity": "v", "gravity": "mg", "centripetal": "tension"},
        vectors=[
            SimulationVector(
                anchor=[-1.85 * reach, 0.0],
                dx=0.0,
                dy=-length,
                role="measure",
                label=f"L = {shown} m",
            )
        ],
        x_min=-reach * 2.4,
        x_max=reach * 2.4,
        y_min=-length * 1.2,
        y_max=length * 0.12,
        alt=(
            f"A {shown} m pendulum swinging back and forth every {plain_number(period)} s. "
            "Tension points toward the pivot, weight downward and velocity along the arc."
        ),
    )


def _oscillation_curve(t_period: float, amplitude: float | None) -> GraphBlockSpec:
    """Two periods of x(t) = A cos(2πt/T).

    The oscillation is the thing worth seeing, so hand P3's player a curve.
    Amplitude only scales the y-axis — the shape and the period are what the
    question is about — so when none is given the plot is normalised rather
    than invented.
    """
    a_plot = abs(amplitude) if amplitude else 1.0
    points = _displacement_samples(t_period, a_plot)
    span = points[-1][0]
    return GraphBlockSpec(
        type="trajectory",
        expr=f"x(t) = {a_plot:g}*cos(2*pi*t/{t_period:.4g})",
        variable="t",
        x_min=0.0,
        x_max=span,
        points=points,
        title=graph_title(SYMBOLS["oscillation"]),
        x_label=axis_label(TIME, "s"),
        # A plot with no amplitude stated is drawn as x/A, a ratio with no unit.
        y_label=axis_label(SYMBOLS["oscillation"], "m") if amplitude else "x/A",
        quantity=SPOKEN["oscillation"],
        trajectory_type="position_vs_time",
    )


def _motion(
    t_period: float,
    amplitude: float | None,
    parameters: dict[str, float],
    *,
    hanging: bool = False,
    spring: bool = True,
) -> tuple[GraphBlockSpec, list[SimulationBlockSpec]]:
    """The displacement graph and the spring that makes it: hanging from above when the words
    hang it, and none for an oscillation not said to be on a spring.

    A normalised plot uses A = 1 so the shape is visible; the scene then
    draws its swing at a display size with no number on it.
    """
    graph = _oscillation_curve(t_period, amplitude)
    if not spring:
        return graph, []
    stated = bool(amplitude)
    shown = abs(amplitude) if amplitude else 1.0
    return graph, [
        _spring_scene(
            graph.points,
            shown,
            stated=stated,
            period=t_period,
            parameters=parameters,
            hanging=hanging,
        )
    ]


def _shm_max_speed(p: dict[str, float], *, hanging: bool = False) -> PhysicsResult:
    """v_max = Aω, from ω itself, the period (2πA/T) or the frequency (2πAf)."""
    amplitude = p["amplitude"]
    if "period" in p:
        omega = 2 * math.pi / p["period"] if p["period"] > 0 else 0.0
        formula = r"v_{max} = \frac{2\pi A}{T}"
        substitution = rf"v_{{max}} = \frac{{2\pi \cdot {amplitude:g}}}{{{p['period']:g}}}"
    elif "freq" in p:
        omega = 2 * math.pi * p["freq"]
        formula = r"v_{max} = 2\pi A f"
        substitution = rf"v_{{max}} = 2\pi \cdot {amplitude:g} \cdot {p['freq']:g}"
    else:
        omega = p["omega"]
        formula = r"v_{max} = A\omega"
        substitution = rf"v_{{max}} = {amplitude:g} \cdot {omega:g}"
    if amplitude <= 0 or omega <= 0:
        raise SolveServiceError("amplitude and angular frequency must be positive")
    v_max = amplitude * omega
    period = 2 * math.pi / omega
    graph, scene = _motion(period, amplitude, p, hanging=hanging, spring=bool(p.get("on_spring")))
    return PhysicsResult(
        answer=f"{substitution} \\approx {v_max:.2f} \\text{{ m/s}}",
        formulas=(formula,),
        substitutions=(substitution,),
        quantities=(QuantityResult("", v_max, "m/s"),),
        graph_specs=[graph],
        simulation_specs=scene,
    )


def solve_spring(intent: PhysicsIntent) -> PhysicsResult:
    p = params_in_si(intent)
    op = intent.physics_op or "spring_force"

    # A pendulum has a length, not a spring constant, so it is answered before
    # the k lookup below rather than after it.
    if op == "pendulum_period":
        return _pendulum_period(p)
    # Like the pendulum above, these need no spring constant, so they are
    # answered before the k lookup rather than after it.
    hanging = intent.scene_setup == "hanging_spring"
    if op == "shm_frequency":
        return _shm_frequency(p, hanging=hanging)

    if op == "shm_max_speed":
        return _shm_max_speed(p, hanging=hanging)

    k = p["k"]
    if k <= 0:
        raise SolveServiceError("spring constant must be positive")

    if op == "spring_force":
        x = p["x"]
        f_val = k * abs(x)
        return PhysicsResult(
            answer=(rf"F = kx = {k:g} \cdot {abs(x):g} \approx {f_val:.2f} \text{{ N}}"),
            formulas=(r"F = kx",),
            substitutions=(rf"F = {k:g} \cdot {abs(x):g}",),
            quantities=(QuantityResult("", f_val, "N"),),
        )

    if op == "shm_period":
        m = p["m"]
        if m <= 0:
            raise SolveServiceError("mass must be positive")
        t_period = 2 * math.pi * math.sqrt(m / k)
        answer = (
            rf"T = 2\pi\sqrt{{\frac{{m}}{{k}}}} = 2\pi\sqrt{{\frac{{{m:g}}}{{{k:g}}}}} "
            rf"\approx {t_period:.2f} \text{{ s}}"
        )

        graph, scene = _motion(t_period, p.get("amplitude"), p, hanging=hanging)
        return PhysicsResult(
            answer=answer,
            formulas=(r"T = 2\pi\sqrt{\frac{m}{k}}",),
            substitutions=(rf"T = 2\pi\sqrt{{\frac{{{m:g}}}{{{k:g}}}}}",),
            quantities=(QuantityResult("", t_period, "s"),),
            graph_specs=[graph],
            simulation_specs=scene,
        )

    raise SolveServiceError(f"unsupported spring op: {op}")


def _pendulum_period(p: dict[str, float]) -> PhysicsResult:
    """A simple pendulum's period, T = 2π√(L/g)."""
    length = p["L"]
    if length <= 0:
        raise SolveServiceError("pendulum length must be positive")
    g = gravity_of(p)
    if g <= 0:
        raise SolveServiceError("gravity must be positive")
    t_period = 2 * math.pi * math.sqrt(length / g)
    answer = (
        rf"T = 2\pi\sqrt{{\frac{{L}}{{g}}}} = 2\pi\sqrt{{\frac{{{length:g}}}{{{g:g}}}}} "
        rf"\approx {t_period:.2f} \text{{ s}}"
    )
    # The pendulum itself, never the spring `_motion` draws: a stated
    # amplitude does not turn a bob on a string into a mass on a spring.
    return PhysicsResult(
        answer=answer,
        formulas=(r"T = 2\pi\sqrt{\frac{L}{g}}",),
        substitutions=(rf"T = 2\pi\sqrt{{\frac{{{length:g}}}{{{g:g}}}}}",),
        quantities=(QuantityResult("", t_period, "s"),),
        simulation_specs=[_pendulum_scene(length, t_period)],
    )


def _shm_frequency(p: dict[str, float], *, hanging: bool = False) -> PhysicsResult:
    """An oscillation's frequency, f = 1/T from a stated period, else f = √(k/m)/2π."""
    if "period" in p:
        t_period = p["period"]
        if t_period <= 0:
            raise SolveServiceError("period must be positive")
        freq = 1 / t_period
        formula = r"f = \frac{1}{T}"
        substitution = rf"f = \frac{{1}}{{{t_period:g}}}"
        shown = (
            rf"f = \frac{{1}}{{T}} = \frac{{1}}{{{t_period:g}}} "
            rf"\approx {freq:.2f} \text{{ Hz}}"
        )
    else:
        mass = p["m"]
        spring_k = p["k"]
        if mass <= 0 or spring_k <= 0:
            raise SolveServiceError("mass and spring constant must be positive")
        freq = math.sqrt(spring_k / mass) / (2 * math.pi)
        t_period = 1 / freq
        formula = r"f = \frac{1}{2\pi}\sqrt{\frac{k}{m}}"
        substitution = rf"f = \frac{{1}}{{2\pi}}\sqrt{{\frac{{{spring_k:g}}}{{{mass:g}}}}}"
        shown = (
            rf"f = \frac{{1}}{{2\pi}}\sqrt{{\frac{{k}}{{m}}}} = "
            rf"\frac{{1}}{{2\pi}}\sqrt{{\frac{{{spring_k:g}}}{{{mass:g}}}}} "
            rf"\approx {freq:.2f} \text{{ Hz}}"
        )
    # A period alone is any oscillation's (a pendulum's, a wave's source): only a mass on a
    # spring, by its stiffness or by the words (``on_spring``), is drawn on one.
    on_spring = "period" not in p or bool(p.get("on_spring"))
    graph, scene = _motion(t_period, p.get("x"), p, hanging=hanging, spring=on_spring)
    return PhysicsResult(
        answer=shown,
        formulas=(formula,),
        substitutions=(substitution,),
        quantities=(QuantityResult("", freq, "Hz"),),
        graph_specs=[graph],
        simulation_specs=scene,
    )
