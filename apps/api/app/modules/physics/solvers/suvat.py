"""SUVAT solvers: motion under any constant acceleration.

v = u + at, s = ut + at^2/2, v^2 = u^2 + 2as, s = (u + v)t/2,
s = vt - at^2/2.

Each equation omits one variable, so the givens choose the equation
rather than the wording choosing it: the same "read the question from its
givens" shape Ohm's law uses, and the reason four sets of phrasing rules were
not needed.
"""

from __future__ import annotations

import math

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.display import plain_number
from app.modules.physics.graph_labels import SYMBOLS, TIME, axis_label, graph_title
from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.solvers.arithmetic import latex_num, quadratic_roots
from app.modules.physics.solvers.line_scenes import LineBody, line_scene
from app.modules.physics.solvers.motion_scenes import vertical_scene
from app.modules.physics.solvers.results import PhysicsResult, QuantityResult
from app.modules.physics.solvers.si import params_in_si
from app.services.solving import SolveServiceError


def motion_condition(intent: PhysicsIntent | None) -> str | None:
    """Explain the physical constraint independently of the numerical answer.
    A second reading can dispute the calculation. The student and any new
    calculation still need to distinguish braking, path length and position."""
    if intent is None or intent.kind != "suvat":
        return None
    p = params_in_si(intent)
    if _braking_stop(p):
        return "Braking acts only until the body stops. It then stays at rest."
    u, a, t = p.get("u"), p.get("a"), p.get("t")
    if intent.physics_op == "suvat_distance" and t is not None:
        v = p.get("v")
        if a is not None and u is not None:
            v = u + a * t
        elif a is not None and v is not None:
            u = v - a * t
        if u is None or v is None or u * v >= 0:
            return None
        if p.get("distance_path", 1.0):
            return (
                "The body reverses direction during this interval. Find total distance "
                "by adding the lengths on either side of zero velocity. The signed change "
                "in position gives displacement."
            )
        return "Displacement combines the signed changes in position on both sides of the turn."
    if u is None or a is None or u * a >= 0:
        return None
    if "d" not in p:
        return None
    if p.get("distance_path", 1.0):
        if p["d"] * 2 * abs(a) <= u * u * (1 + 1e-9):
            return None  # covered before it turns back
        return (
            "The given distance counts travel on both legs. Compare it with the distance "
            "to zero velocity. Only the remaining distance belongs to the return leg."
        )
    return "The given displacement is signed. Check every nonnegative time at that position."


def _braking_stop(p: dict[str, float]) -> tuple[float, float, float] | None:
    """(u, a, when it stops) for a body its brakes slow: it stops at |u|/|a| and stays.
    None for a body that speeds up, or one a force like gravity turns back (a throw up),
    which keeps going the other way."""
    u, a = p.get("u"), p.get("a")
    if not p.get("halts") or u is None or a is None or u * a >= 0:
        return None
    return u, a, -u / a


def _repeated_position(p: dict[str, float], *, speed: bool) -> PhysicsResult | None:
    """A signed position can be crossed twice. Keep both visits in time
    order, with the same speed but different velocities."""
    u, a, d = p.get("u"), p.get("a"), p.get("d")
    if u is None or not a or d is None or "t" in p or p.get("distance_path", 1.0) or p.get("halts"):
        return None
    if u * a >= 0 or d * u < 0 or math.isclose(u * u, -2 * a * d, rel_tol=1e-10):
        return None
    times = quadratic_roots(0.5 * a, u, -d)
    if len(times) != 2 or times[0] < 0:
        return None
    velocities = tuple(u + a * t for t in times)
    values = tuple(
        QuantityResult("", v, "m/s", f"{plain_number(t)} s", "at")
        for v, t in zip(velocities, times, strict=True)
    )
    rows = [
        rf"{latex_num(d)} = {latex_num(u)} t + \tfrac{{1}}{{2}} \cdot {latex_num(a)} t^2",
        *(
            rf"t = {t:g}\ \mathrm{{s}},\quad "
            rf"v = {u:g} + {latex_num(a)} \cdot {t:g} = {v:g}\ \mathrm{{m/s}}"
            for v, t in zip(velocities, times, strict=True)
        ),
    ]
    if speed:
        values = (QuantityResult("", abs(velocities[0]), "m/s"),)
        rows.append(rf"|v| = {abs(velocities[0]):g}\ \mathrm{{m/s}}")
    return PhysicsResult(
        answer=r";\quad ".join(rows),
        formulas=(r"s = ut + \tfrac{1}{2}at^2", "v = u + at"),
        substitutions=tuple(rows),
        quantities=values,
    )


def _velocity_at_position(
    u: float, a: float, d: float, *, path: bool, halts: bool
) -> tuple[float, str, str, str]:
    """Select the physical sign of the square root. A path counts each leg
    positively. A displacement can be visited twice, with opposite velocities."""
    if not u and not a and d:
        raise SolveServiceError("a stationary body cannot cover that distance")
    if path and d < 0:
        raise SolveServiceError("path length cannot be negative")
    s = math.copysign(d, u or a) if path else d
    square = u * u + 2 * a * s
    if math.isclose(u * u, -2 * a * s, rel_tol=1e-10):
        square = 0.0
    if square < 0:
        if not path or halts:
            raise SolveServiceError("the body stops before that distance")
        # Past the turn d = (u² + v²) / (2|a|). The return leg follows a.
        value = math.copysign(math.sqrt(-square), a)
        radicand = r"2|a|d - u^2"
        numbers = rf"2 \cdot {abs(a):g} \cdot {d:g} - {latex_num(u, square=True)}"
    else:
        speed = math.sqrt(square)
        if path:
            value = math.copysign(speed, u or a)
        elif not a:
            if u * d < 0:
                raise SolveServiceError("unreachable displacement at constant velocity")
            value = u
        else:
            candidates = {
                v for v in (speed, -speed) if (v - u) / a >= 0 and not (halts and u * v < 0)
            }
            if len(candidates) != 1:
                raise SolveServiceError("displacement does not identify one reachable velocity")
            value = candidates.pop()
        operator = "-" if path and s < 0 else "+"
        length = "d" if path else "s"
        radicand = f"u^2 {operator} 2a{length}"
        numbers = (
            rf"{latex_num(u, square=True)} {operator} 2 \cdot {latex_num(a)} \cdot {latex_num(d)}"
        )
    sign = "-" if value < 0 else ""
    formula = rf"v = {sign}\sqrt{{{radicand}}}"
    plugged = rf"{sign}\sqrt{{{numbers}}}"
    return value, f"{formula} = {plugged}", formula, f"v = {plugged}"


def _suvat_velocity(p: dict[str, float]) -> tuple[float, str, str, str]:
    u, a, t, d = p.get("u"), p.get("a"), p.get("t"), p.get("d")
    braking = _braking_stop(p)
    if braking is not None and t is not None and t > braking[2]:
        # Braking stops it at |u|/|a| and it stays at rest: not u + at, which would reverse it.
        u, a, stop = braking
        plugged = rf"\frac{{{abs(u):g}}}{{{abs(a):g}}} = {stop:g}\ \mathrm{{s}}"
        return (
            0.0,
            rf"t_{{stop}} = \frac{{|u|}}{{|a|}} = {plugged} < {t:g}\ \mathrm{{s}},\ v = 0",
            r"t_{stop} = \frac{|u|}{|a|}",
            rf"t_{{stop}} = {plugged}",
        )
    if u is not None and a is not None and t is not None:
        plugged = rf"{u:g} + {latex_num(a)} \cdot {t:g}"
        return u + a * t, rf"v = u + at = {plugged}", r"v = u + at", rf"v = {plugged}"
    if u is not None and a is not None and d is not None:
        return _velocity_at_position(
            u, a, d, path=bool(p.get("distance_path", 1.0)), halts=braking is not None
        )
    if u is not None and d is not None and t is not None:
        if t == 0:
            raise SolveServiceError("time must be non-zero")
        plugged = rf"\frac{{2 \cdot {d:g}}}{{{t:g}}} - {u:g}"
        return (
            2 * d / t - u,
            rf"s = \tfrac{{1}}{{2}}(u + v)t \Rightarrow v = \frac{{2s}}{{t}} - u = {plugged}",
            r"v = \frac{2s}{t} - u",
            rf"v = {plugged}",
        )
    raise SolveServiceError("not enough givens for a final velocity")


def _out_and_back(
    p: dict[str, float], initial: float, final: float, acceleration: float
) -> tuple[str, str]:
    """A motion that turns back, worked out and back, u²/2|a| + v²/2|a|: the school form,
    never the integral of |v| a grade-9 student never met (physics QA round, 2026-12-01).
    Its substitution puts both legs over the one denominator.
    Written in the givens' own symbols (a speed worked out from a time is written as one),
    so a displacement law above it is seen to give another number and is left out."""
    u, v, a, t = p.get("u"), p.get("v"), p.get("a"), p.get("t")
    first, second = latex_num(initial, square=True), latex_num(final, square=True)
    if a is None and t is not None:
        # No acceleration given: |a| = |v - u|/t.
        formula = r"s = \frac{(u^2 + v^2)\,t}{2|v - u|}"
        size = abs(final - initial)
        return formula, rf"s = \frac{{({first} + {second}) \cdot {t:g}}}{{2 \cdot {size:g}}}"
    out = "(v - at)" if u is None else "u"
    back = "(u + at)" if v is None else "v"
    formula = rf"s = \frac{{{out}^2}}{{2|a|}} + \frac{{{back}^2}}{{2|a|}}"
    # One fraction: each leg rounded on its own row would not add up to the total shown
    # (16.67 + 20.17 over 36.8333, review of #2680).
    return formula, rf"s = \frac{{{first} + {second}}}{{2\cdot {abs(acceleration):g}}}"


def _suvat_distance(p: dict[str, float]) -> tuple[float, str, str, str]:
    u, v, a, t = p.get("u"), p.get("v"), p.get("a"), p.get("t")
    braking = _braking_stop(p)
    if braking is not None and t is not None and t > braking[2]:
        # Braking stops it before the time asked: it goes its stopping distance and no more.
        u, a, _ = braking
        if not p.get("distance_path", 1.0):
            signed = rf"-\frac{{{latex_num(u, square=True)}}}{{2 \cdot ({a:g})}}"
            return -u * u / (2 * a), f"s = {signed}", r"s = -\frac{u^2}{2a}", f"s = {signed}"
        plugged = rf"\frac{{{latex_num(u, square=True)}}}{{2 \cdot {abs(a):g}}}"
        return (
            u * u / (2 * abs(a)),
            rf"s = \frac{{u^2}}{{2|a|}} = {plugged}",
            r"s = \frac{u^2}{2|a|}",
            rf"s = {plugged}",
        )
    if p.get("distance_path", 1.0):
        initial, final = u, v
        if initial is not None and a is not None and t is not None:
            final = initial + a * t
        elif final is not None and a is not None and t is not None:
            initial = final - a * t
        if initial is not None and final is not None and initial * final < 0:
            acceleration = a if a is not None else (final - initial) / t if t else None
            if acceleration is None or acceleration == 0:
                raise SolveServiceError("reversal needs a nonzero acceleration")
            distance = (initial * initial + final * final) / (2 * abs(acceleration))
            formula, substitution = _out_and_back(p, initial, final, acceleration)
            return (
                distance,
                formula + " = " + substitution.split(" = ", 1)[1],
                formula,
                substitution,
            )
    if u is not None and a is not None and t is not None:
        plugged = rf"{u:g} \cdot {t:g} + 0.5 \cdot {latex_num(a)} \cdot {latex_num(t, square=True)}"
        return (
            u * t + 0.5 * a * t * t,
            rf"s = ut + \tfrac{{1}}{{2}}at^2 = {plugged}",
            r"s = ut + \tfrac{1}{2}at^2",
            rf"s = {plugged}",
        )
    if u is not None and v is not None and a is not None:
        if a == 0:
            raise SolveServiceError("acceleration must be non-zero to find a distance this way")
        plugged = (
            rf"\frac{{{latex_num(v, square=True)} - {latex_num(u, square=True)}}}"
            rf"{{2 \cdot {latex_num(a)}}}"
        )
        return (
            (v * v - u * u) / (2 * a),
            rf"v^2 = u^2 + 2as \Rightarrow s = \frac{{v^2 - u^2}}{{2a}} = {plugged}",
            r"s = \frac{v^2 - u^2}{2a}",
            rf"s = {plugged}",
        )
    if u is not None and v is not None and t is not None:
        plugged = rf"0.5 \cdot ({u:g} + {v:g}) \cdot {t:g}"
        return (
            0.5 * (u + v) * t,
            rf"s = \tfrac{{1}}{{2}}(u + v)t = {plugged}",
            r"s = \tfrac{1}{2}(u + v)t",
            rf"s = {plugged}",
        )
    # s = vt - (1/2)at^2 is the same constant-acceleration law with u eliminated.
    # Opposite signs mean the body reversed, so the expression is the
    # displacement and not the distance traveled.
    if v is not None and a is not None and t is not None:
        initial = v - a * t
        if initial * v < 0 and p.get("distance_path", 1.0):
            raise SolveServiceError(
                "the body reverses direction, so this is not the distance traveled"
            )
        plugged = rf"{v:g} \cdot {t:g} - 0.5 \cdot {latex_num(a)} \cdot {latex_num(t, square=True)}"
        return (
            v * t - 0.5 * a * t * t,
            rf"s = vt - \tfrac{{1}}{{2}}at^2 = {plugged}",
            r"s = vt - \tfrac{1}{2}at^2",
            rf"s = {plugged}",
        )
    raise SolveServiceError("not enough givens for a distance")


def _suvat_time(p: dict[str, float]) -> tuple[float, str, str, str]:
    u, v, a, d = p.get("u"), p.get("v"), p.get("a"), p.get("d")
    if u is not None and v is not None and a is not None:
        if a == 0:
            raise SolveServiceError("acceleration must be non-zero to find a time this way")
        plugged = rf"\frac{{{v:g} - {u:g}}}{{{latex_num(a)}}}"
        return (
            (v - u) / a,
            rf"v = u + at \Rightarrow t = \frac{{v - u}}{{a}} = {plugged}",
            r"t = \frac{v - u}{a}",
            rf"t = {plugged}",
        )
    if u is not None and a is not None and d is not None:
        # ½at² + ut - s = 0; the earliest non-negative root is the physical one.
        candidates = [root for root in quadratic_roots(0.5 * a, u, -d) if root >= 0]
        if not candidates:
            raise SolveServiceError("the body never reaches that distance")
        return (
            candidates[0],
            rf"s = ut + \tfrac{{1}}{{2}}at^2 \Rightarrow 0.5 \cdot {latex_num(a)} t^2 + "
            rf"{u:g}t = {d:g}",
            r"\tfrac{1}{2}at^2 + ut - s = 0",
            rf"\tfrac{{1}}{{2}} \cdot {latex_num(a)} t^2 + {latex_num(u)} t - {d:g} = 0",
        )
    if u is not None and v is not None and d is not None:
        if u + v == 0:
            raise SolveServiceError("average velocity is zero, so no time follows")
        plugged = rf"\frac{{2 \cdot {d:g}}}{{{u:g} + {v:g}}}"
        return (
            2 * d / (u + v),
            rf"s = \tfrac{{1}}{{2}}(u + v)t \Rightarrow t = \frac{{2s}}{{u + v}} = {plugged}",
            r"t = \frac{2s}{u + v}",
            rf"t = {plugged}",
        )
    raise SolveServiceError("not enough givens for a time")


def _suvat_acceleration(p: dict[str, float]) -> tuple[float, str, str, str]:
    u, v, t, d = p.get("u"), p.get("v"), p.get("t"), p.get("d")
    if u is not None and v is not None and t is not None:
        if t == 0:
            raise SolveServiceError("time must be non-zero")
        plugged = rf"\frac{{{v:g} - {u:g}}}{{{t:g}}}"
        return (
            (v - u) / t,
            rf"v = u + at \Rightarrow a = \frac{{v - u}}{{t}} = {plugged}",
            r"a = \frac{v - u}{t}",
            rf"a = {plugged}",
        )
    if u is not None and v is not None and d is not None:
        if d == 0:
            raise SolveServiceError("distance must be non-zero")
        plugged = (
            rf"\frac{{{latex_num(v, square=True)} - {latex_num(u, square=True)}}}"
            rf"{{2 \cdot {d:g}}}"
        )
        return (
            (v * v - u * u) / (2 * d),
            rf"v^2 = u^2 + 2as \Rightarrow a = \frac{{v^2 - u^2}}{{2s}} = {plugged}",
            r"a = \frac{v^2 - u^2}{2s}",
            rf"a = {plugged}",
        )
    if u is not None and t is not None and d is not None:
        if t == 0:
            raise SolveServiceError("time must be non-zero")
        plugged = rf"\frac{{2({d:g} - {u:g} \cdot {t:g})}}{{{latex_num(t, square=True)}}}"
        return (
            2 * (d - u * t) / (t * t),
            rf"s = ut + \tfrac{{1}}{{2}}at^2 \Rightarrow a = \frac{{2(s - ut)}}{{t^2}} = {plugged}",
            r"a = \frac{2(s - ut)}{t^2}",
            rf"a = {plugged}",
        )
    raise SolveServiceError("not enough givens for an acceleration")


_SUVAT_OPS = {
    "suvat_velocity": (_suvat_velocity, "m/s"),
    "suvat_distance": (_suvat_distance, "m"),
    "suvat_time": (_suvat_time, "s"),
    "suvat_acceleration": (_suvat_acceleration, "m/s^2"),
}


def _suvat_graph(
    op: str, p: dict[str, float], solved: dict[str, float], *, speed: bool = False
) -> list[GraphBlockSpec]:
    """A plot of the quantity the question actually asked for.

    Every op used to get the same velocity-against-time line, on the reasoning
    that its slope *is* the acceleration. That is true and it was still wrong:
    "how far does a car go in 5 s" was answered 37.50 m under a chart climbing
    to 15 m/s. The 37.50 is the area under that line — a real relationship, and
    not the one on screen, with nothing saying so. Worse, two different
    questions about the same journey drew byte-identical charts, which reads as
    a duplication bug rather than a wrong axis.

    So a distance question gets distance against time, and the curve bends the
    way s = ut + ½at² bends. Needs u, a and a span; without all three there is
    nothing honest to draw.
    """
    known = {**p, **solved}
    u, a, t_end = known.get("u"), known.get("a"), known.get("t")
    # s = vt - (1/2)at^2 states the final speed instead of u. The curve still
    # needs the starting speed, and v = u + at recovers it.
    final_speed = known.get("v")
    if u is None and final_speed is not None and a is not None and t_end is not None:
        u = final_speed - a * t_end
    if u is None or a is None or t_end is None or t_end <= 0:
        return []

    # Solving *for* a time plots whichever variable the givens carry to its
    # target: a stated final velocity makes it a velocity question, a stated
    # distance a distance one.
    wants_distance = op == "suvat_distance" or (op == "suvat_time" and "d" in known)

    n_points = 60
    dt = t_end / (n_points - 1)
    braking = _braking_stop(known)
    halted = braking is not None and braking[2] < t_end
    moving_until = min(braking[2], t_end) if braking else t_end
    times = [i * dt for i in range(n_points)]
    stop = -u / a if a else -1.0
    if (halted or speed) and 0 < stop < t_end and stop not in times:
        times.append(stop)
        times.sort()
    if wants_distance:
        path_distance = bool(p.get("distance_path", 1.0))

        def position(time: float) -> float:
            displacement = u * time + 0.5 * a * time**2
            if path_distance and 0 < stop < time:
                turning = u * stop + 0.5 * a * stop**2
                return abs(turning) + abs(displacement - turning)
            return abs(displacement) if path_distance else displacement

        points = [[t, position(min(t, moving_until))] for t in times]
        path_symbol = SYMBOLS["distance" if path_distance else "displacement"]
        spec = GraphBlockSpec(
            type="trajectory",
            expr="s(t)"
            if halted
            else f"s(t) = integral(abs({u:g}+{a:g}*t),t)"
            if path_distance
            else f"s(t) = {u:g}*t + {0.5 * a:g}*t^2",
            variable="t",
            x_min=0.0,
            x_max=t_end,
            points=points,
            title=graph_title(path_symbol),
            x_label=axis_label(TIME, "s"),
            y_label=axis_label(path_symbol, "m"),
            quantity="distance" if path_distance else "displacement",
            trajectory_type="position_vs_time",
        )
    else:
        symbol = SYMBOLS["speed" if speed else "velocity"]
        points = []
        for t in times:
            v = u + a * min(t, moving_until)
            points.append([round(t, 4), round(abs(v) if speed else v, 4)])
        linear = f"{u:g} + {a:g}*t"
        expr = f"|v(t)| = abs({linear})" if speed else f"v(t) = {linear}"
        spec = GraphBlockSpec(
            type="trajectory",
            expr=f"{symbol}(t)" if halted else expr,
            variable="t",
            x_min=0.0,
            x_max=t_end,
            points=points,
            title=graph_title(symbol),
            x_label=axis_label(TIME, "s"),
            y_label=axis_label(symbol, "m/s"),
            quantity="speed" if speed else "velocity",
            trajectory_type="velocity_vs_time",
        )
    return [spec]


def _suvat_motion(known: dict[str, float]) -> list[SimulationBlockSpec]:
    """The motion itself, asked to be seen: u, a and t, the last two from v when not given."""
    u, a, t, v = (known.get(name) for name in ("u", "a", "t", "v"))
    if u is None and v is not None and a is not None and t is not None:
        u = v - a * t
    if a is None and u is not None and v is not None and t:
        a = (v - u) / t
    if t is None and u is not None and v is not None and a:
        t = (v - u) / a
    if u is None or a is None or t is None or t <= 0:
        return []
    halts = bool(known.get("halts"))
    scene = line_scene(
        [LineBody(u, a, halts=halts)],
        t,
        alt=(
            f"A body starting at {plain_number(u)} m/s with an acceleration of "
            f"{plain_number(a)} m/s², for {plain_number(t)} s."
        ),
    )
    return [scene] if scene is not None else []


def solve_suvat(intent: PhysicsIntent) -> PhysicsResult:
    p = params_in_si(intent)
    op = intent.physics_op or "suvat_velocity"
    entry = _SUVAT_OPS.get(op)
    if entry is None:
        raise SolveServiceError(f"unsupported suvat op: {op}")
    compute, unit = entry

    if p.get("t", 0.0) < 0:
        raise SolveServiceError("elapsed time cannot be negative")
    if all(name in p for name in ("u", "v", "a")) and p["a"] and (p["v"] - p["u"]) / p["a"] < 0:
        raise SolveServiceError("the stated velocities require a negative elapsed time")
    if all(name in p for name in ("u", "v", "a", "t")) and not math.isclose(
        p["v"],
        p["u"] + p["a"] * p["t"],
        rel_tol=1e-9,
        abs_tol=1e-9,
    ):
        raise SolveServiceError("the stated motion is inconsistent")

    if op == "suvat_velocity":
        repeated = _repeated_position(p, speed=intent.answer_magnitude)
        if repeated is not None:
            return repeated
    value, workings, formula, substitution = compute(p)
    if not math.isfinite(value):
        raise SolveServiceError("suvat solution is not finite")
    # A negative time or distance means the givens describe no real motion —
    # better refused than reported, since the arithmetic looks fine either way.
    if op == "suvat_distance" and p.get("distance_path", 1.0) and value < 0:
        formula = "s = |" + formula.split(" = ", 1)[1] + "|"
        substitution = "s = |" + substitution.split(" = ", 1)[1] + "|"
        workings = substitution
        value = abs(value)
    if (
        op == "suvat_time" or (op == "suvat_distance" and p.get("distance_path", 1.0))
    ) and value < 0:
        raise SolveServiceError(f"negative {op.removeprefix('suvat_')} from these givens")

    solved = {
        "suvat_velocity": "v",
        "suvat_distance": "d",
        "suvat_time": "t",
        "suvat_acceleration": "a",
    }.get(op)
    if "d" in p:
        known = {**p, **({solved: value} if solved else {})}
        initial, final, acceleration, duration = (known.get(name) for name in ("u", "v", "a", "t"))
        if duration is None and initial is not None and final is not None and acceleration:
            duration = (final - initial) / acceleration
        if (
            duration is not None
            and initial is not None
            and final is None
            and acceleration is not None
        ):
            final = initial + acceleration * duration
        if initial is not None and final is not None and duration is not None:
            implied = 0.5 * (initial + final) * duration
            if p.get("distance_path", 1.0):
                implied = abs(implied)
                if initial * final < 0 and initial != final:
                    implied = (initial**2 + final**2) * duration / (2 * abs(final - initial))
            if duration < 0 or not math.isclose(implied, p["d"], rel_tol=1e-8, abs_tol=1e-8):
                raise SolveServiceError("the motion does not cover the stated distance")
    known = {**p, **({solved: value} if solved else {})}
    # A release from rest under the stated g falls: the drop itself, never a level line.
    drop = (
        vertical_scene(0, 0, abs(p["a"]), p["t"], ground=False)
        if intent.scene_setup == "vertical_drop" and p.get("a") and p.get("t", 0) > 0
        else None
    )
    motion = [drop] if drop is not None else _suvat_motion(known) if intent.shown else []
    return PhysicsResult(
        simulation_specs=motion,
        answer=rf"{workings} \approx {value:.2f} \text{{ {unit} }}",
        formulas=(formula,),
        substitutions=(substitution,),
        quantities=(QuantityResult("", value, unit),),
        graph_specs=[]
        if drop is not None
        else _suvat_graph(
            op,
            p,
            {solved: value} if solved else {},
            speed=op == "suvat_velocity" and intent.answer_magnitude,
        ),
    )
