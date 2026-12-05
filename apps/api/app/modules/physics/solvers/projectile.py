"""Projectile solvers: 2D motion at an angle.

x(t) = v0 cos(theta) t, y(t) = v0 sin(theta) t - g t^2 / 2,
range R = v0^2 sin(2 theta) / g, peak height H = v0^2 sin^2(theta) / (2g).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import NamedTuple

from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solvers.arithmetic import latex_num
from app.modules.physics.solvers.motion_scenes import projectile_scene
from app.modules.physics.solvers.results import PhysicsResult, QuantityResult
from app.modules.physics.solvers.si import gravity_of, params_in_si
from app.services.solving import SolveServiceError


def _peak(v0: float, theta: float, h0: float, g: float) -> float:
    """The solved top a picture labels, to nine places: sin's last bit differs between
    platforms' maths libraries (a stored reply read 5.096839959225278 on one, …279 on
    another)."""
    return round(h0 + max(v0 * math.sin(theta), 0.0) ** 2 / (2 * g), 9)


def _flight_from_a_height(
    v0: float, theta: float, h0: float, g: float
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The time to land from a height, solved as a student writes it: thrown level, the fall
    alone, t = √(2h₀/g); thrown at an angle, the positive root of ½gt² - v₀ sinθ t - h₀ = 0.
    The equation alone, then the card, skipped the step that solves it (feature
    walkthrough, 2026-12-02)."""
    if math.isclose(math.sin(theta), 0.0, abs_tol=1e-12):
        return (r"t = \sqrt{\frac{2h_0}{g}}",), (rf"t = \sqrt{{\frac{{2 \cdot {h0:g}}}{{{g:g}}}}}",)
    degrees = _shown_degrees(theta)
    root = r"t = \frac{v_0 \sin(\theta) + \sqrt{(v_0 \sin(\theta))^2 + 2 g h_0}}{g}"
    plugged = (
        rf"t = \frac{{{v0:g}\sin({degrees}^\circ) + \sqrt{{({v0:g}\sin({degrees}^\circ))^2"
        rf" + 2 \cdot {g:g} \cdot {h0:g}}}}}{{{g:g}}}"
    )
    return (r"\tfrac{1}{2} g t^2 - v_0 \sin(\theta) t - h_0 = 0", root), (plugged,)


def _shown_degrees(radians: float) -> str:
    """Degree label for a launch angle that was supplied in degrees."""
    deg = math.degrees(radians)
    tenths = round(deg, 1)
    if abs(tenths - round(tenths)) < 1e-9:
        return f"{round(tenths):.0f}"
    return f"{tenths:.1f}"


def _projectile_max_height_substitution(intent: PhysicsIntent) -> str:
    """Peak height with the launch angle in degrees, not the SI radian."""
    from app.modules.physics.display import latex_given

    params = intent.physics_params or {}
    rise = (
        rf"\frac{{{latex_given(params['v0'])}^2 "
        rf"\sin^2({latex_given(params['angle'])}^\circ)}}"
        rf"{{2 \cdot {latex_given(params['g'])}}}"
    )
    # An unstated launch height is no "0 +" in the working: the rise is the answer.
    if "h0" not in params:
        return rf"H_{{max}} = {rise}"
    return rf"H_{{max}} = {latex_given(params['h0'])} + {rise}"


@dataclass(frozen=True)
class _Flight:
    """A launch solved to its landing: speed, angle (radians), height, gravity, flight time."""

    v0: float
    theta: float
    h0: float
    g: float
    t_flight: float


class _Worked(NamedTuple):
    """One op's answer line, its quantity, and the formulas and substitutions shown."""

    answer: str
    quantity: QuantityResult
    formulas: tuple[str, ...]
    substitutions: tuple[str, ...]


def solve_projectile(intent: PhysicsIntent) -> PhysicsResult:
    p = params_in_si(intent)
    g = gravity_of(p)
    v0 = p["v0"]
    # No default. The extractor's `range` initializer was one half of the bug
    # this fixes; leaving the other half here would keep an opless intent
    # answering with a distance instead of failing where it can be seen.
    op = intent.physics_op or ""
    h0 = p.get("h0", 0.0)

    if op == "launch_angle":
        return _solve_launch_angle(p, v0, g)

    theta = p["angle"]  # radians (converted by params_in_si)
    flight = _Flight(v0, theta, h0, g, _flight_time(v0, theta, h0, g))
    if op == "range":
        worked = _range_working(flight)
    elif op == "max_height":
        worked = _max_height_working(flight, intent)
    elif op == "time_of_flight":
        worked = _time_of_flight_working(flight)
    elif op == "impact_speed":
        worked = _impact_speed_working(flight)
    else:
        raise SolveServiceError(f"unsupported projectile op: {op}")

    # One picture: the arc with its range, height and launch angle on it. A
    # trajectory graph beside it plotted the same samples a second time.
    scene = projectile_scene(
        _flight_path(flight), v0, theta, h0, flight.t_flight, peak=_peak(v0, theta, h0, g)
    )
    return PhysicsResult(
        answer=worked.answer,
        quantities=(worked.quantity,),
        formulas=worked.formulas,
        substitutions=worked.substitutions,
        simulation_specs=[scene],
    )


def _solve_launch_angle(p: dict[str, float], v0: float, g: float) -> PhysicsResult:
    """The launch angle for a stated range: R = v0² sin(2θ)/g inverted.

    The one op whose unknown is the angle, so it is answered before the angle is
    read. Two angles give the same range, θ and 90° - θ, and both are answers; at
    the maximum range they coincide at 45°.
    """
    if v0 <= 0:
        raise SolveServiceError("launch speed must be positive")
    r_target = p["d"]
    ratio = r_target * g / (v0 * v0)
    if not -1.0 <= ratio <= 1.0:
        raise SolveServiceError("that range is out of reach at this speed")
    deg_val = math.degrees(0.5 * math.asin(ratio))
    steep = 90.0 - deg_val
    angles = (deg_val,) if math.isclose(deg_val, steep) else (deg_val, steep)
    shown = r" \text{ or } ".join(rf"{angle:.2f}^\circ" for angle in angles)
    return PhysicsResult(
        answer=(
            rf"\theta = \tfrac{{1}}{{2}} \arcsin\!\left(\frac{{Rg}}{{v_0^2}}\right) = "
            rf"\tfrac{{1}}{{2}} \arcsin\!\left(\frac{{{r_target:g} \cdot {g:g}}}"
            rf"{{{latex_num(v0, square=True)}}}\right) \approx {shown}"
        ),
        formulas=(
            r"\theta = \tfrac{1}{2} \arcsin\!\left(\frac{Rg}{v_0^2}\right)",
            r"\theta' = 90^\circ - \theta",
        ),
        substitutions=(
            rf"\theta = \tfrac{{1}}{{2}} \arcsin\!\left(\frac{{{r_target:g} \cdot {g:g}}}"
            rf"{{{latex_num(v0, square=True)}}}\right)",
        ),
        quantities=tuple(QuantityResult("", angle, "deg") for angle in angles),
        joiner=" or ",
    )


def _flight_time(v0: float, theta: float, h0: float, g: float) -> float:
    """The time until the projectile lands, from its launch height or back to it."""
    if h0 > 0:
        # y = h0 + v0 sinθ t - ½ g t² = 0 → ½ g t² - v0 sinθ t - h0 = 0
        a = 0.5 * g
        b = -v0 * math.sin(theta)
        c = -h0
        disc = b * b - 4 * a * c
        if disc < 0:
            raise SolveServiceError("projectile has no positive flight time")
        t_flight = (-b + math.sqrt(disc)) / (2 * a)
    else:
        t_flight = 2 * v0 * math.sin(theta) / g
    if t_flight <= 0:
        raise SolveServiceError("projectile has no positive flight time")
    return t_flight


def _range_working(flight: _Flight) -> _Worked:
    """The horizontal range: v0² sin(2θ)/g from the ground, v0 cosθ t from a height."""
    v0, theta, h0, g, t_flight = flight.v0, flight.theta, flight.h0, flight.g, flight.t_flight
    formulas: tuple[str, ...]
    substitutions: tuple[str, ...]
    if h0 > 0:
        r_val = v0 * math.cos(theta) * t_flight
    else:
        r_val = v0**2 * math.sin(2 * theta) / g
    deg = math.degrees(theta)
    v0_sq = latex_num(v0, square=True)
    if h0 <= 0:
        answer_latex = (
            rf"R = \frac{{v_0^2 \sin(2\theta)}}{{g}} = "
            rf"\frac{{{v0_sq} \cdot \sin({deg:.1f}^\circ \cdot 2)}}{{{g:g}}} "
            rf"\approx {r_val:.2f} \text{{ m}}"
        )
        formulas = (r"R = \frac{v_0^2 \sin(2\theta)}{g}",)
        substitutions = (rf"R = \frac{{{v0_sq} \cdot \sin({deg:.1f}^\circ \cdot 2)}}{{{g:g}}}",)
    else:
        from app.modules.physics.display import latex_given

        answer_latex = rf"R = v_0 \cos(\theta)\, t \approx {r_val:.2f} \text{{ m}}"
        formulas = (r"R = v_0 \cos(\theta)\, t",)
        # The flight time as worked (0.403863 s): at two places, 0.4 s, it no longer gave R.
        time = latex_given(t_flight)
        substitutions = (rf"R = {v0:g}\cos({_shown_degrees(theta)}^\circ)\cdot {time}",)
    return _Worked(answer_latex, QuantityResult("", r_val, "m"), formulas, substitutions)


def _max_height_working(flight: _Flight, intent: PhysicsIntent) -> _Worked:
    """The peak height above the ground, H = h0 + v0² sin²θ / (2g)."""
    v0, theta, h0, g = flight.v0, flight.theta, flight.h0, flight.g
    h_val = h0 + v0**2 * math.sin(theta) ** 2 / (2 * g)
    answer_latex = (
        rf"H = h_0 + \frac{{v_0^2 \sin^2(\theta)}}{{2g}} = "
        rf"{h_val:.2f} \text{{ m}}"
    )
    formulas = (
        (r"H = h_0 + \frac{v_0^2 \sin^2(\theta)}{2g}",)
        if "h0" in (intent.physics_params or {})
        else (r"H = \frac{v_0^2 \sin^2(\theta)}{2g}",)
    )
    return _Worked(
        answer_latex,
        QuantityResult("", h_val, "m"),
        formulas,
        (_projectile_max_height_substitution(intent),),
    )


def _time_of_flight_working(flight: _Flight) -> _Worked:
    """The flight time, 2 v0 sinθ / g from the ground or the landing root from a height."""
    v0, theta, h0, g, t_flight = flight.v0, flight.theta, flight.h0, flight.g, flight.t_flight
    formulas: tuple[str, ...]
    substitutions: tuple[str, ...]
    # t_flight is already in hand — both branches above compute it to build
    # the trajectory, whatever the question asked for.
    if h0 <= 0:
        answer_latex = (
            rf"t = \frac{{2 v_0 \sin(\theta)}}{{g}} = "
            rf"\frac{{2 \cdot {v0:g} \cdot \sin({math.degrees(theta):.1f}^\circ)}}{{{g:g}}} "
            rf"\approx {t_flight:.2f} \text{{ s}}"
        )
        formulas = (r"t = \frac{2 v_0 \sin(\theta)}{g}",)
        substitutions = (
            rf"t_{{flight}} = \frac{{2 \cdot {v0:g} \cdot "
            rf"\sin({math.degrees(theta):.1f}^\circ)}}{{{g:g}}}",
        )
    else:
        formulas, substitutions = _flight_from_a_height(v0, theta, h0, g)
        answer_latex = f"{substitutions[0]} \\approx {t_flight:.2f} \\text{{ s}}"
    return _Worked(answer_latex, QuantityResult("", t_flight, "s"), formulas, substitutions)


def _impact_speed_working(flight: _Flight) -> _Worked:
    """The landing speed from its horizontal and vertical components."""
    v0, theta, g, t_flight = flight.v0, flight.theta, flight.g, flight.t_flight
    v_x = v0 * math.cos(theta)
    v_y = v0 * math.sin(theta) - g * t_flight
    speed_val = math.hypot(v_x, v_y)
    answer_latex = (
        rf"v = \sqrt{{v_x^2 + v_y^2}} = "
        rf"\sqrt{{{v_x:.2f}^2 + ({v_y:.2f})^2}} "
        rf"\approx {speed_val:.2f} \text{{ m/s}}"
    )
    return _Worked(
        answer_latex,
        QuantityResult("", speed_val, "m/s"),
        (r"v = \sqrt{v_x^2 + v_y^2}",),
        (rf"v_{{impact}} = \sqrt{{{v_x:.2f}^2 + ({v_y:.2f})^2}}",),
    )


def _flight_path(flight: _Flight) -> list[list[float]]:
    """The solved path: (x(t), y(t)) from t = 0 to the landing, never below the ground."""
    v0, theta, h0, g, t_flight = flight.v0, flight.theta, flight.h0, flight.g, flight.t_flight
    n_points = 100
    dt = t_flight / (n_points - 1)
    points: list[list[float]] = []
    for i in range(n_points):
        ti = i * dt
        xi = v0 * math.cos(theta) * ti
        yi = h0 + v0 * math.sin(theta) * ti - 0.5 * g * ti**2
        if yi < 0:
            yi = 0.0
        points.append([xi, float(yi)])
    return points
