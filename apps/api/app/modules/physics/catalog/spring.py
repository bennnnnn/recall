"""Verified spring operations."""

from __future__ import annotations

from app.services.law_binding.labels import LABELS
from app.services.law_binding.spec import Binding, FormulaSpec, FormulaVariant, formula, var
from app.services.law_binding.words import COMBINED_RESULT

_G = var("g", "g", "meter / second ** 2", fallback="gravity")

# How far a mass on a spring swings: "amplitude 5 cm", "pulled 20 cm and released".
_AMPLITUDE = var(
    "amplitude",
    "A",
    "meter",
    words=(
        "amplitude",
        "pulled",
        "displaced",
        "stretched",
        "compressed",
        "pushed",
        "released",
    ),
    needs_words=True,
)
# A mass the words hang from the spring: its picture bobs below a fixed support rather than
# sliding on a floor (``solvers/oscillations``). Never a value of the law.
_HANGING = var(
    "hanging",
    "hanging",
    dimensionless=True,
    visible=False,
    implied=(("hang", 1.0), ("hangs", 1.0), ("hanging", 1.0), ("hung", 1.0), ("suspended", 1.0)),
)
# Pendulums the simple pendulum's laws do not give: a body swinging on its own shape, one
# going round, one twisting on a wire, two joined (review of #2677: "a double pendulum with
# 1 m arms" got a checked 2.01 s, and its picture a simple pendulum).
OTHER_PENDULUMS = (
    "physical pendulum",
    "compound pendulum",
    "conical",
    "torsion",
    "double pendulum",
)
# A spring's stretch; its amplitude is the stretch at the turning point (``labels``).
_EXTENSION = var("x", "x", "meter", words=("amplitude",))
# An energy balance names a later state, not the stretch stated: conservation and the
# work-energy theorem (the energy extractor's sentences, ``extractors.oscillations``).
ENERGY_BALANCE = (
    "conservation of energy",
    "mechanical energy",
    "energy is conserved",
    "work-energy",
    "work energy theorem",
    "net work",
)
# A spring's stretch or compression, as a question names it.
_STRETCH_WORDS = (
    "compressed",
    "compression",
    "compress",
    "stretched",
    "stretch",
    "extension",
    "extended",
    "displaced",
    "pulled",
    "pushed",
    "amplitude",
)
# The amplitude of any body in simple harmonic motion, named only as one ("an amplitude of
# 0.1 m"). Its own input, never the spring's stretch: read as ``x``, the Given line called
# a piston's amplitude its "extension" (live round, 2026-11-14).
OSCILLATION_AMPLITUDE = var("amplitude", "A", "meter", words=("amplitude",), needs_words=True)
_SPRING_SHM = ("spring", "oscillat", "simple harmonic", "shm")
# Any body that swings back and forth: on a spring, a pendulum's bob, a tuning fork's prong.
SHM_CUES = (*_SPRING_SHM, "harmonic", "pendulum", "vibrat", "swing")
_MAX_SPEED_ASKS = (
    "maximum speed",
    "max speed",
    "maximum velocity",
    "max velocity",
    "peak speed",
    "greatest speed",
    "top speed",
)
MAX_ACCELERATION_ASKS = (
    "maximum acceleration",
    "max acceleration",
    "peak acceleration",
    "greatest acceleration",
)


SPECS: tuple[FormulaSpec, ...] = (
    # A mass on a spring passes its centre at Aω, ω = √(k/m). Without this a
    # "max speed?" was answered with the period, 0.314 s.
    formula(
        "spring_max_speed",
        "spring",
        "Simple-harmonic-motion equation",
        "v_{max}",
        base_latex=r"v_{max} = A\omega = A\sqrt{\frac{k}{m}}",
        assumptions=("no friction or damping",),
        expression="amplitude*sqrt(k/m)",
        variables=(_AMPLITUDE, var("k", "k", "newton / meter"), var("m", "m", "kilogram")),
        binding=Binding(
            asks=_MAX_SPEED_ASKS,
            result=("meter / second",),
            inputs=(frozenset({"amplitude", "k", "m"}),),
            cues=_SPRING_SHM,
            nonnegative=True,
        ),
    ),
    # And it turns at the ends with Aω² = kA/m.
    formula(
        "spring_max_acceleration",
        "spring",
        "Simple-harmonic-motion equation",
        "a_{max}",
        base_latex=r"a_{max} = A\omega^2 = \frac{kA}{m}",
        assumptions=("no friction or damping",),
        expression="k*amplitude/m",
        variables=(_AMPLITUDE, var("k", "k", "newton / meter"), var("m", "m", "kilogram")),
        binding=Binding(
            asks=MAX_ACCELERATION_ASKS,
            result=("meter / second ** 2",),
            inputs=(frozenset({"amplitude", "k", "m"}),),
            cues=_SPRING_SHM,
            nonnegative=True,
        ),
    ),
    formula(
        "spring_force",
        "spring",
        "Hooke's law",
        "F",
        variables=(
            var("k", "k", "newton / meter"),
            _EXTENSION,
        ),
    ),
    # Bound by its own name, so "elastic potential energy" is never mgh's "potential energy"
    # with a spring's compression as a height (physics QA round, 2026-12-01: a 0.10 m
    # compression and the next part's 0.050 kg ball gave a checked 0.0491 J for 1.0 J).
    formula(
        "spring_energy",
        "spring",
        "Elastic potential-energy formula",
        "E_p",
        base_latex=r"E_p = \tfrac{1}{2} k x^2",
        expression="k*x**2/2",
        variables=(
            var("k", "k", "newton / meter"),
            # Bound only as a stretch or compression: a drop height onto a spring is none
            # (review of #2678: "dropped from 0.5 m onto a spring" was carded ½k(0.5)²).
            var("x", "x", "meter", words=_STRETCH_WORDS, needs_words=True),
        ),
        binding=Binding(
            asks=(
                "elastic potential energy",
                "elastic energy",
                "spring potential energy",
                "energy stored in the spring",
            ),
            result=("joule",),
            inputs=(frozenset({"k", "x"}),),
            cues=("spring", "elastic"),
            # One spring's energy: springs joined in parallel or series store another (review
            # of #2678: two 200 N/m springs in parallel were carded 1 J for 2 J). Its stated
            # stretch only: an energy balance or a later state ("back at its natural length")
            # asks another (review of #2678: a checked 1 J for 0 J).
            excludes=(
                "springs",
                "parallel",
                "series",
                *ENERGY_BALANCE,
                "natural length",
                "equilibrium",
            ),
            nonnegative=True,
        ),
    ),
    formula(
        "shm_period",
        "spring",
        "Simple-harmonic-motion equation",
        "T",
        variables=(
            var("k", "k", "newton / meter"),
            var("m", "m", "kilogram"),
            # The size of the swing its graph draws, never a stretch.
            _AMPLITUDE,
            _HANGING,
        ),
    ),
    formula(
        "pendulum_period",
        "spring",
        "Simple-harmonic-motion equation",
        "T",
        assumptions=("small-angle approximation",),
        variables=(
            var("L", "L", "meter"),
            var("g", "g", "meter / second ** 2"),
        ),
    ),
    formula(
        "shm_frequency",
        "spring",
        "Simple-harmonic-motion equation",
        "f",
        variables=(
            var("period", "T", "second"),
            var("k", "k", "newton / meter"),
            var("m", "m", "kilogram"),
            _HANGING,
        ),
    ),
    # Any body in simple harmonic motion passes its centre at Aω, with ω = 2π/T = 2πf.
    # Without the period and frequency forms, "amplitude 0.1 m and period 2 s: maximum
    # speed?" was read as v = d/t, 0.05 m/s for 0.314 (audit 2026-11-13).
    formula(
        "shm_max_speed",
        "spring",
        "Simple-harmonic-motion equation",
        "v_{max}",
        base_latex=r"v_{max} = A\omega",
        variants=(
            FormulaVariant(latex=r"v_{max} = \frac{2\pi A}{T}", present=frozenset({"period"})),
            FormulaVariant(latex=r"v_{max} = 2\pi A f", present=frozenset({"freq"})),
        ),
        assumptions=("simple harmonic motion",),
        variables=(
            OSCILLATION_AMPLITUDE,
            var("omega", r"\omega", "radian / second"),
            # "For 10 s" is how long it swung, not its period.
            var("period", "T", "second", words=LABELS["period"], needs_words=True),
            var("freq", "f", "hertz"),
            # Only a mass said to be on a spring is drawn on one: a pendulum bob, a piston
            # and a tuning fork's prong swing the same curve.
            var(
                "on_spring",
                "spring",
                dimensionless=True,
                visible=False,
                implied=(("spring", 1.0),),
            ),
        ),
        binding=Binding(
            asks=_MAX_SPEED_ASKS,
            result=("meter / second",),
            inputs=tuple(
                frozenset({"amplitude", rate, *spring})
                for rate in ("omega", "period", "freq")
                for spring in ((), ("on_spring",))
            ),
            cues=SHM_CUES,
            nonnegative=True,
        ),
    ),
    formula(
        "torsional_period",
        "spring",
        "Torsional-pendulum period",
        "T",
        base_latex=r"T = 2\pi\sqrt{I/\kappa}",
        expression="2*pi*sqrt(inertia/kappa)",
        variables=(
            var("inertia", "I", "kilogram * meter ** 2"),
            var(
                "kappa",
                r"\kappa",
                "newton * meter / radian",
                words=("torsion",),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("period",),
            result=("second",),
            inputs=(frozenset({"inertia", "kappa"}),),
            cues=("torsional",),
            nonnegative=True,
        ),
    ),
    formula(
        "springs_parallel",
        "spring",
        "Springs in parallel",
        "k",
        base_latex="k = k_1 + k_2",
        expression="k1+k2",
        variables=(
            var("k1", "k_1", "newton / meter"),
            var("k2", "k_2", "newton / meter"),
        ),
        binding=Binding(
            asks=("spring constant", "equivalent spring constant", "effective spring constant"),
            result=("newton / meter",),
            inputs=(frozenset({"k1", "k2"}),),
            cues=("in parallel",),
            excludes=("series",),
            interchangeable=("k1", "k2"),
            # "a combined spring constant of 500 N/m" is the result, not a spring.
            result_labels=COMBINED_RESULT,
            nonnegative=True,
        ),
    ),
    formula(
        "springs_series",
        "spring",
        "Springs in series",
        "k",
        base_latex=r"\frac{1}{k} = \frac{1}{k_1}+\frac{1}{k_2}",
        expression="1/(1/k1+1/k2)",
        variables=(
            var("k1", "k_1", "newton / meter"),
            var("k2", "k_2", "newton / meter"),
        ),
        binding=Binding(
            asks=("spring constant", "equivalent spring constant", "effective spring constant"),
            result=("newton / meter",),
            inputs=(frozenset({"k1", "k2"}),),
            cues=("in series",),
            excludes=("parallel",),
            interchangeable=("k1", "k2"),
            result_labels=COMBINED_RESULT,
            nonnegative=True,
        ),
    ),
    formula(
        "physical_pendulum_period",
        "spring",
        "Physical-pendulum period",
        "T",
        base_latex=r"T = 2\pi\sqrt{\frac{I}{mgd}}",
        assumptions=("the swing is a small angle",),
        expression="2*pi*sqrt(inertia/(m*g*L))",
        variables=(
            var("inertia", "I", "kilogram * meter ** 2"),
            var("m", "m", "kilogram"),
            var("L", "d", "meter"),
            _G,
        ),
        binding=Binding(
            asks=("period",),
            result=("second",),
            inputs=(frozenset({"g", "inertia", "L", "m"}),),
            cues=("physical pendulum", "compound pendulum", "bar pendulum"),
            nonnegative=True,
        ),
    ),
    formula(
        "conical_pendulum_period",
        "spring",
        "Conical-pendulum period",
        "T",
        base_latex=r"T = 2\pi\sqrt{\frac{L\cos\theta}{g}}",
        expression="2*pi*sqrt(L*cos(angle_cone)/g)",
        variables=(
            var("L", "L", "meter"),
            var("angle_cone", r"\theta", dimensionless=True),
            _G,
        ),
        binding=Binding(
            asks=("period",),
            result=("second",),
            inputs=(frozenset({"angle_cone", "g", "L"}),),
            cues=("conical pendulum",),
            nonnegative=True,
        ),
    ),
    # A hanging mass stretches a spring until kx = mg.
    formula(
        "spring_constant_hanging",
        "spring",
        "Hooke's law",
        "k",
        base_latex=r"k = \frac{m g}{x}",
        expression="m*g/x",
        variables=(
            var("m", "m", "kilogram"),
            var("g", "g", "meter / second ** 2", fallback="gravity"),
            var("x", "x", "meter"),
        ),
        binding=Binding(
            asks=("spring constant", "stiffness"),
            result=("newton / meter",),
            inputs=(frozenset({"m", "g", "x"}),),
            cues=("hang", "hangs", "hanging", "hung", "suspended"),
            nonnegative=True,
        ),
    ),
    formula(
        "spring_constant_force",
        "spring",
        "Hooke's law",
        "k",
        base_latex=r"k = \frac{F}{x}",
        expression="F/x",
        variables=(var("F", "F", "newton"), var("x", "x", "meter")),
        binding=Binding(
            asks=("spring constant", "stiffness"),
            result=("newton / meter",),
            inputs=(frozenset({"F", "x"}),),
            nonnegative=True,
        ),
    ),
    # The stretch a force gives a spring of known stiffness: x = F / k. "A spring of
    # constant 100 N/m is pulled by 10 N; find the extension" had no law to answer it.
    formula(
        "spring_extension",
        "spring",
        "Hooke's law",
        "x",
        base_latex=r"x = \frac{F}{k}",
        expression="F/k",
        variables=(var("F", "F", "newton"), var("k", "k", "newton / meter")),
        binding=Binding(
            asks=("extension", "stretch", "compression"),
            result=("meter",),
            inputs=(frozenset({"F", "k"}),),
            nonnegative=True,
        ),
    ),
    # A pendulum's length for a wanted period: L = g (T / 2 pi)^2.
    formula(
        "pendulum_length",
        "spring",
        "Simple pendulum",
        "L",
        base_latex=r"L = g\left(\frac{T}{2\pi}\right)^2",
        assumptions=("small swings",),
        expression="g*(period/(2*pi))**2",
        variables=(
            var("g", "g", "meter / second ** 2", fallback="gravity"),
            var("period", "T", "second"),
        ),
        binding=Binding(
            asks=("length", "how long"),
            result=("meter",),
            inputs=(frozenset({"g", "period"}),),
            cues=("pendulum",),
            nonnegative=True,
        ),
    ),
    # A simple pendulum's frequency: f = (1/2π)√(g/L). 1.2 m swings at 0.455 Hz.
    formula(
        "pendulum_frequency",
        "spring",
        "Simple pendulum",
        "f",
        base_latex=r"f = \frac{1}{2\pi}\sqrt{\frac{g}{L}}",
        assumptions=("small swings",),
        expression="sqrt(g/L)/(2*pi)",
        variables=(
            var("g", "g", "meter / second ** 2", fallback="gravity"),
            var("L", "L", "meter"),
        ),
        binding=Binding(
            asks=("frequency",),
            result=("hertz",),
            inputs=(frozenset({"g", "L"}),),
            cues=("pendulum",),
            excludes=(*OTHER_PENDULUMS, "angular"),
            nonnegative=True,
        ),
    ),
    # The mass a spring of stiffness k swings with a period T: m = k(T/2π)².
    formula(
        "spring_mass_from_period",
        "spring",
        "Mass-spring period",
        "m",
        base_latex=r"T = 2\pi\sqrt{\frac{m}{k}}",
        expression="k*(period/(2*pi))**2",
        variables=(var("k", "k", "newton / meter"), var("period", "T", "second")),
        binding=Binding(
            asks=("mass", "how heavy"),
            result=("kilogram",),
            inputs=(frozenset({"k", "period"}),),
            cues=("spring",),
            excludes=("pendulum",),
            nonnegative=True,
        ),
    ),
    # A count of oscillations in a stated time.
    formula(
        "frequency_from_count",
        "spring",
        "Frequency",
        "f",
        base_latex=r"f = \frac{n}{t}",
        expression="count/t",
        variables=(var("count", "n", dimensionless=True), var("t", "t", "second")),
        binding=Binding(
            asks=("frequency",),
            result=("hertz",),
            inputs=(frozenset({"count", "t"}),),
            nonnegative=True,
        ),
    ),
    formula(
        "period_from_count",
        "spring",
        "Period",
        "T",
        base_latex=r"T = \frac{t}{n}",
        expression="t/count",
        variables=(var("count", "n", dimensionless=True), var("t", "t", "second")),
        binding=Binding(
            asks=("period",),
            result=("second",),
            inputs=(frozenset({"count", "t"}),),
            nonnegative=True,
        ),
    ),
)
