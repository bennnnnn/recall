"""Verified friction operations."""

from __future__ import annotations

import math
from collections.abc import Mapping

from app.services.law_binding.spec import Binding, FormulaSpec, FormulaVariant, formula, var


def _too_weak_up_the_slope(v: Mapping[str, float]) -> str:
    """What a force too weak to speed a body up a slope leaves, worked out from the values:
    at rest it stays put while the force holds it against slipping, and slides down at its own
    rate when it does not (review of #2980: a note giving both cases, and the law's negative
    -1.60 m/s², invited "slides down at 1.60 m/s²"). One μ is taken for both frictions."""
    m, g, theta, mu, force = v["m"], v["g"], v["angle"], v["mu"], v["F"]
    weight_along, friction = m * g * math.sin(theta), mu * m * g * math.cos(theta)
    said = (
        f"The force up the slope, F = {force:.2f} N, is less than the weight's pull down it and "
        f"friction together, mg sin θ + μmg cos θ = {weight_along + friction:.2f} N, so it "
        "cannot speed the body up the slope; one already moving up slows down. "
    )
    if force >= weight_along - friction:
        held = (
            "friction alone holds it on this slope (tan θ ≤ μ)"
            if weight_along <= friction
            else f"F is at least mg sin θ \u2212 μmg cos θ = {weight_along - friction:.2f} N"
        )
        return f"{said}With these values {held}, so a body at rest stays at rest: a = 0."
    down = (weight_along - friction - force) / m
    return (
        f"{said}With these values F is less than mg sin θ \u2212 μmg cos θ = "
        f"{weight_along - friction:.2f} N, so a body at rest slides down the slope at "
        f"a = (mg sin θ \u2212 μmg cos θ \u2212 F)/m = {down:.2f} m/s²."
    )


_STATE = (
    var("static_equilibrium", "static", dimensionless=True, visible=False),
    var("motion_sign", "direction", dimensionless=True, visible=False),
    var("released_from_rest", "initial", dimensionless=True, visible=False),
)

SPECS: tuple[FormulaSpec, ...] = (
    formula(
        "friction_force",
        "friction",
        "Friction law",
        "f",
        variables=(
            *_STATE,
            var("angle", r"\theta", dimensionless=True),
            var("g", "g", "meter / second ** 2"),
            var("m", "m", "kilogram"),
            var("mu", r"\mu", dimensionless=True),
        ),
    ),
    formula(
        "normal_force",
        "friction",
        "Normal-force balance",
        "N",
        variables=(
            *_STATE,
            var("angle", r"\theta", dimensionless=True),
            var("g", "g", "meter / second ** 2"),
            var("m", "m", "kilogram"),
            var("mu", r"\mu", dimensionless=True),
        ),
    ),
    formula(
        "incline_acceleration",
        "friction",
        "Inclined-plane force equation",
        "a",
        variables=(
            *_STATE,
            var("angle", r"\theta", dimensionless=True),
            var("g", "g", "meter / second ** 2"),
            var("m", "m", "kilogram"),
            var("mu", r"\mu", dimensionless=True),
        ),
    ),
    formula(
        "incline_sliding",
        "friction",
        "Static-friction threshold",
        r"\text{Will it start sliding?}",
        base_latex=(
            r"F_{g,\parallel} > f_{s,\max}"
            r" \quad\Longleftrightarrow\quad "
            r"mg\sin\theta > \mu_s mg\cos\theta"
        ),
        variables=(
            var("angle", r"\theta", dimensionless=True),
            var("g", "g", "meter / second ** 2"),
            var("m", "m", "kilogram"),
            var("mu_s", r"\mu_s", dimensionless=True),
        ),
        variants=(
            FormulaVariant(
                present=frozenset({"mu_s"}),
                lines=(
                    r"F_{g,\parallel}=mg\sin\theta",
                    r"f_{s,\max}=\mu_sN=\mu_smg\cos\theta",
                    r"F_{g,\parallel}>f_{s,\max}"
                    r" \quad\Longleftrightarrow\quad "
                    r"mg\sin\theta>\mu_smg\cos\theta",
                ),
            ),
        ),
    ),
    formula(
        "friction_coefficient",
        "friction",
        "Friction law",
        "\\mu",
        variables=(
            var("angle", r"\theta", dimensionless=True),
            var("g", "g", "meter / second ** 2"),
        ),
    ),
    formula(
        "minimum_force",
        "friction",
        "Friction law",
        "F_{min}",
        variables=(
            var("angle", r"\theta", dimensionless=True),
            var("g", "g", "meter / second ** 2"),
            var("m", "m", "kilogram"),
            var("mu", r"\mu", dimensionless=True),
        ),
    ),
    # Pulled along a level floor against kinetic friction.
    formula(
        "applied_friction_acceleration",
        "friction",
        "Newton's second law with friction",
        "a",
        base_latex=r"F - \mu mg = ma",
        assumptions=("a horizontal pull on a level surface", "kinetic friction"),
        expression="(F - mu*m*g)/m",
        variables=(
            var("F", "F", "newton"),
            var("g", "g", "meter / second ** 2", fallback="gravity"),
            var("m", "m", "kilogram"),
            var("mu", r"\mu", dimensionless=True),
        ),
        binding=Binding(
            asks=("acceleration",),
            result=("meter / second ** 2",),
            inputs=(frozenset({"F", "g", "m", "mu"}),),
            cues=("friction",),
            excludes=("static", "rests", "resting", "at rest"),
            # Friction stronger than the pull leaves the body at rest, not
            # accelerating backwards.
            nonnegative=True,
            negative_means=(
                "the applied force is weaker than friction, μmg, so it cannot speed the body up: "
                "one at rest stays at rest (a = 0), and one already sliding slows down."
            ),
        ),
    ),
    # Pulled along a level floor by a rope at an angle above the horizontal:
    # only F cos θ pulls it along, and F sin θ lifts it, so the floor pushes
    # back with mg - F sin θ and friction is μ times that. A push angled below
    # the horizontal presses it down instead: mg + F sin θ. 150 N at 30° on
    # 25 kg with μ = 0.2 is 3.83 m/s²; the level-pull law left the angle out.
    formula(
        "angled_pull_friction_acceleration",
        "friction",
        "Newton's second law with friction",
        "a",
        base_latex=r"F\cos\theta - \mu(mg - F\sin\theta) = ma",
        assumptions=(
            "a level surface, the force at θ above the horizontal",
            "kinetic friction",
        ),
        expression="(F*cos(angle) - mu*(m*g - F*sin(angle)))/m",
        variants=(
            FormulaVariant(
                latex=r"F\cos\theta - \mu(mg + F\sin\theta) = ma",
                present=frozenset({"push_down"}),
                assumptions=(
                    "a level surface, the force at θ below the horizontal",
                    "kinetic friction",
                ),
                expression="(F*cos(angle) - mu*(m*g + F*sin(angle)))/m",
            ),
        ),
        variables=(
            var("F", "F", "newton"),
            var("g", "g", "meter / second ** 2", fallback="gravity"),
            var("m", "m", "kilogram"),
            var("angle", r"\theta", dimensionless=True),
            var("mu", r"\mu", dimensionless=True, implied=(("frictionless", 0.0),)),
            var(
                "push_down",
                "",
                dimensionless=True,
                visible=False,
                implied=(("below the horizontal", 1.0), ("below horizontal", 1.0)),
            ),
        ),
        binding=Binding(
            asks=("acceleration",),
            result=("meter / second ** 2",),
            inputs=(
                frozenset({"F", "g", "m", "angle", "mu"}),
                frozenset({"F", "g", "m", "angle", "mu", "push_down"}),
            ),
            cues=(
                "above the horizontal",
                "above horizontal",
                "below the horizontal",
                "below horizontal",
            ),
            # An incline's angle is its slope, not the rope's; a static body
            # does not accelerate.
            excludes=(
                "incline",
                "slope",
                "ramp",
                "hill",
                "static",
                "rests",
                "at rest",
                "vertical",
            ),
            # Friction stronger than the pull leaves the body at rest.
            nonnegative=True,
            negative_means=(
                "the force's part along the floor, F cos θ, is weaker than friction, μ times "
                "the floor's normal force, so it cannot speed the body up: one at rest stays at "
                "rest (a = 0), and one already sliding slows down."
            ),
            # A rope steep enough to lift the crate leaves no floor to press on.
            requires=("m*g - F*sin(angle)",),
        ),
    ),
    # Pushed or pulled up an incline by a force along it. The incline law alone
    # left the push out: 30 N up a frictionless 25° slope gave 4.15 m/s² down
    # the slope instead of 5.85 m/s² up it.
    formula(
        "incline_push_acceleration",
        "friction",
        "Newton's second law along an incline",
        "a",
        base_latex=r"F - mg\sin\theta - \mu mg\cos\theta = ma",
        assumptions=(
            "the force acts along the slope, up it",
            "kinetic friction opposes the motion up the slope",
        ),
        expression="(F - m*g*(sin(angle) + mu*cos(angle)))/m",
        variables=(
            var("F", "F", "newton"),
            var("g", "g", "meter / second ** 2", fallback="gravity"),
            var("m", "m", "kilogram"),
            var("angle", r"\theta", dimensionless=True),
            var(
                "mu",
                r"\mu",
                dimensionless=True,
                implied=(("frictionless", 0.0), ("smooth", 0.0)),
            ),
        ),
        binding=Binding(
            asks=("acceleration",),
            result=("meter / second ** 2",),
            inputs=(frozenset({"F", "g", "m", "angle", "mu"}),),
            # A force that pushes or pulls a body up the slope acts along it, as textbooks
            # write it: "im pushing it up the ramp" (QA chat, 2026-12-09: unread, the reply had
            # the box slide down the ramp). A bare "pushed up" names no slope (a wall, review).
            cues=(
                "parallel to the slope",
                "parallel to the incline",
                "parallel to the ramp",
                "along the slope",
                "along the incline",
                "along the ramp",
                "up the slope",
                "up the incline",
                "up the ramp",
                "up a slope",
                "up an incline",
                "up a ramp",
                # "pushed up a 30 degree ramp", "pushes a 2 kg box up a rough 30-degree
                # incline": the push, a few words, then the slope, its angle and a word before.
                r"re:(?<![\w])(?:push|pull)\w*(?: [\w.-]+){0,4} up (?:the|an?) (?:[a-z]+ )?"
                r"(?:\d+(?:\.\d+)?[ -]?(?:°|degrees?|deg)[ -])?(?:[a-z]+ )?"
                r"(?:ramp|slope|incline|hill)",
            ),
            # A horizontal push up a slope presses it in as well (F cos θ along it), a push
            # that stops leaves a body slowing on its own, and a wall is no slope: none is
            # this law (review). Each word is a stem: "stop" is "stops", "stopped" too.
            excludes=(
                "horizontal force",
                "horizontally",
                "a horizontal",
                "is horizontal",
                "horizontal push",
                "horizontal pull",
                "parallel to the horizontal",
                "parallel to the ground",
                "parallel to the floor",
                "down the",
                "static",
                "rests",
                "at rest",
                "stop",
                "ends",
                "ended",
                "let go",
                "no longer",
                "remove",
                "release",
                "wall",
                "vertical",
                # A rope at an angle to the slope pulls partly into it.
                r"re:\d ?(?:°|degrees?) (?:to|above|with) the (?:slope|incline|ramp|hill)",
            ),
            # A push too weak to move it up the slope: it does not accelerate up.
            nonnegative=True,
            negative_case=_too_weak_up_the_slope,
        ),
    ),
    # Pushed at a steady speed: the push only balances kinetic friction, μmg.
    formula(
        "constant_velocity_push",
        "friction",
        "Friction law",
        "F",
        base_latex=r"F = \mu m g",
        assumptions=("a horizontal push on a level floor", "kinetic friction"),
        expression="mu*m*g",
        variables=(
            var("m", "m", "kilogram"),
            var("mu", r"\mu", dimensionless=True),
            var("g", "g", "meter / second ** 2", fallback="gravity"),
        ),
        binding=Binding(
            asks=("horizontal force", "force", "how hard", "push", "pull"),
            result=("newton",),
            inputs=(frozenset({"g", "m", "mu"}),),
            cues=(
                "constant velocity",
                "constant speed",
                "steady speed",
                "steady velocity",
                "uniform velocity",
                "uniform speed",
            ),
            excludes=(
                "incline",
                "slope",
                "ramp",
                "hill",
                "angle",
                "above the horizontal",
                "below the horizontal",
                "accelerat",
                "static",
                "start",
            ),
            nonnegative=True,
        ),
    ),
    # Friction alone slows a sliding body at mu*g.
    formula(
        "friction_deceleration",
        "friction",
        "Friction law",
        "a",
        base_latex=r"a = \mu g",
        assumptions=("friction is the only horizontal force",),
        expression="mu*g",
        variables=(
            var("mu", r"\mu", dimensionless=True),
            var("g", "g", "meter / second ** 2", fallback="gravity"),
        ),
        binding=Binding(
            asks=("maximum deceleration", "deceleration", "maximum acceleration"),
            result=("meter / second ** 2",),
            inputs=(frozenset({"mu", "g"}),),
            cues=("friction", "coefficient"),
            nonnegative=True,
        ),
    ),
    formula(
        "friction_sliding_distance",
        "friction",
        "Friction law",
        "d",
        base_latex=r"d = \frac{v^2}{2 \mu g}",
        assumptions=("friction is the only horizontal force",),
        expression="v**2/(2*mu*g)",
        variables=(
            var("v", "v", "meter / second"),
            var("mu", r"\mu", dimensionless=True),
            var("g", "g", "meter / second ** 2", fallback="gravity"),
        ),
        binding=Binding(
            asks=("how far", "distance", "stopping distance"),
            result=("meter",),
            inputs=(frozenset({"v", "mu", "g"}),),
            cues=("friction", "coefficient"),
            nonnegative=True,
        ),
    ),
)
