"""Verified waves operations."""

from __future__ import annotations

import re

from app.services.law_binding.spec import Binding, FormulaSpec, FormulaVariant, formula, var
from app.services.units import CELSIUS_OFFSET_K

# A standing wave's ends, read once for the resonance law and the waves extractor alike
# (``standing_mode_factor``), and checked only when they are unmistakable. Every round of
# phrases found a new wording ("one of its ends", "the other end being free", "stopped at a
# fret", a pulley at one end; reviews of #2819), so the table is narrow: each wording below
# with the holder it is said of, and the k of f_n = n v / (k L). A question that names any
# other end, or no holder the wording needs, gets no checked answer; the model's own answer
# stands. A string or wire whose words say nothing of its ends is fixed at both (n v / 2L).
_PIPE = r"\b(?:pipes?|tubes?)\b"
_STRUNG = r"\b(?:strings?|wires?)\b"
_ROD = r"\b(?:rods?|bars?)\b"
# A bare "closed pipe" or "open pipe" counts only at the start or right after an article or a
# length: any other word before it ("fully closed", "half open", "closed-closed") says more
# than the textbook's pipe, and gets no checked answer.
_BARE = r"(?:^|(?:\b(?:a|an|the|one|this|that|each)|\d(?:\.\d+)?\s*(?:c?m|mm|metres?|meters?)?)\s+)"
STANDING_ENDS: tuple[tuple[str, str, float], ...] = (
    # Consume a complete pair before reading either end on its own.
    (
        r"\b(?:closed at one end (?:and )?open|open at one end (?:and )?closed)"
        r" at the other(?: end)?\b",
        _PIPE,
        4.0,
    ),
    # A quarter-wave resonator: odd harmonics only.
    (r"\bclosed at one end\b|\bopen at one end\b", _PIPE, 4.0),
    (r"\bclosed[-\u2013]open\b|\bopen[-\u2013]closed\b|\bstopped (?:pipe|tube)s?\b", _PIPE, 4.0),
    # A textbook's bare "closed pipe" is closed at one end.
    (_BARE + r"closed (?:organ )?(?:pipe|tube)s?\b", _PIPE, 4.0),
    # A half-wave one.
    (
        r"\b(?:open|closed) at both ends\b|\bopen[-\u2013]open\b|\bclosed[-\u2013]closed\b"
        r"|" + _BARE + r"open (?:organ )?(?:pipe|tube)s?\b",
        _PIPE,
        2.0,
    ),
    (r"\b(?:fixed|clamped) at both ends\b", _STRUNG, 2.0),
    (r"\bfree at both ends\b|\bfree ends\b", _ROD, 2.0),
)
# Any other word about an end: a wording the table does not hold.
_END_TALK = re.compile(
    r"\bends?\b|\bhalf[-\s]?open\b|\b(?:closed|open|opened|free|fixed|clamped|stopped|tied|"
    r"loose|attached|pulleys?|frets?)\b"
)


def standing_mode_factor(lower: str) -> float | None:
    """The k the lowered words' ends give, when they are unmistakable (``STANDING_ENDS``);
    None for any other wording of an end."""
    rest, factors = lower, set()
    for wording, holder, factor in STANDING_ENDS:
        if re.search(wording, rest) is None:
            continue
        if re.search(holder, lower) is None:
            return None
        factors.add(factor)
        rest = re.sub(wording, " ", rest)
    if _END_TALK.search(rest) is not None or len(factors) > 1:
        return None
    if factors:
        return factors.pop()
    return 2.0 if re.search(_STRUNG, lower) else None


_MODE_FACTOR = var(
    "mode_factor",
    "mode_factor",
    dimensionless=True,
    visible=False,
    implied_by=standing_mode_factor,
)


_POWER = var("power", "P", "watt")

_AREA = var("area", "A", "meter ** 2")

_DENSITY = var("rho", r"\rho", "kilogram / meter ** 3", words=("density",), needs_words=True)

_FIELD_E = var("e_field", "E", "volt / meter")

_FIELD_B = var("b_field", "B", "tesla")


SPECS: tuple[FormulaSpec, ...] = (
    formula(
        "wave_speed",
        "waves",
        "Wave equation",
        "v",
        base_latex="v = f\\lambda",
        variables=(
            var("freq", "f", "hertz"),
            var("wavelength", r"\lambda", "meter"),
        ),
    ),
    formula(
        "wavelength",
        "waves",
        "Wave equation",
        "\\lambda",
        base_latex="v = f\\lambda",
        variables=(
            var("freq", "f", "hertz"),
            var("v_wave", "v", "meter / second"),
        ),
    ),
    formula(
        "wave_frequency",
        "waves",
        "Wave equation",
        "f",
        base_latex="v = f\\lambda",
        variables=(
            var("v_wave", "v", "meter / second"),
            var("wavelength", r"\lambda", "meter"),
        ),
    ),
    formula(
        "wave_frequency_from_period",
        "waves",
        "Frequency-period relation",
        "f",
        base_latex="f = \\frac{1}{T}",
        variables=(var("period", "T", "second"),),
    ),
    formula(
        "wave_period",
        "waves",
        "Frequency-period relation",
        "T",
        base_latex="f = \\frac{1}{T}",
        variables=(var("freq", "f", "hertz"),),
    ),
    formula(
        "doppler_frequency",
        "waves",
        "Doppler-effect equation",
        "f'",
        base_latex=r"f' = f\frac{v}{v - v_s}",
        assumptions=("the observer is stationary",),
        variants=(
            FormulaVariant(
                present=frozenset({"v_obs"}),
                latex=r"f' = f\frac{v+v_o}{v-v_s}",
                assumptions=("motion is along the line joining the source and the observer",),
            ),
        ),
        variables=(
            var("freq", "f", "hertz"),
            var("v_obs", "v_o", "meter / second"),
            var("v_sound", "v", "meter / second"),
            var("v_src", "v_s", "meter / second"),
        ),
    ),
    formula(
        "string_wave_speed",
        "waves",
        "Wave speed on a string",
        "v",
        base_latex="v = \\sqrt{\\frac{T}{\\mu}}",
        variables=(
            var("linear_density", r"\mu", "kilogram / meter"),
            var("tension", "T", "newton"),
        ),
    ),
    formula(
        "resonance_frequency",
        "waves",
        "Standing-wave resonance",
        "f_n",
        base_latex=r"f_n = \frac{nv}{2L}",
        variants=(
            FormulaVariant(
                equals=(("mode_factor", 4.0),),
                latex=r"f_n = \frac{nv}{4L}",
            ),
        ),
        variables=(
            var("L", "L", "meter"),
            var(
                "harmonic",
                "n",
                dimensionless=True,
                implied=(
                    ("fundamental", 1.0),
                    ("first harmonic", 1.0),
                    ("second harmonic", 2.0),
                    ("third harmonic", 3.0),
                    ("fourth harmonic", 4.0),
                    ("fifth harmonic", 5.0),
                    ("1st harmonic", 1.0),
                    ("2nd harmonic", 2.0),
                    ("3rd harmonic", 3.0),
                    ("4th harmonic", 4.0),
                    ("5th harmonic", 5.0),
                ),
            ),
            # A string or an open pipe is n·v/2L; one closed or free end n·v/4L.
            _MODE_FACTOR,
            var("v_wave", "v", "meter / second"),
            # Not in the formula: whether the scene draws a pipe or a string.
            # An open pipe and a string share n·v/2L but not the picture: a
            # pipe's open end is a displacement antinode, a string's end a node.
            var("pipe", "pipe", dimensionless=True, visible=False, implied=(("pipe", 1.0),)),
        ),
        binding=Binding(
            asks=("fundamental frequency", "frequency"),
            result=("hertz",),
            inputs=(
                frozenset({"L", "harmonic", "mode_factor", "v_wave"}),
                frozenset({"L", "harmonic", "mode_factor", "v_wave", "pipe"}),
            ),
            cues=("string", "pipe"),
            nonnegative=True,
        ),
    ),
    formula(
        "sound_intensity",
        "waves",
        "Spherical-wave intensity",
        "I",
        base_latex="I = \\frac{P}{4\\pi r^2}",
        variables=(
            var("r", "r", "meter"),
            var("sound_power", "P", "watt"),
        ),
    ),
    formula(
        "beat_frequency",
        "waves",
        "Beat-frequency relation",
        "f_b",
        base_latex="f_b = \\lvert f_1 - f_2 \\rvert",
        variables=(
            var("freq", "f_1", "hertz"),
            var("freq2", "f_2", "hertz"),
        ),
    ),
    formula(
        "ideal_gas_sound_speed",
        "waves",
        "Speed of sound in an ideal gas",
        "v",
        base_latex=r"v = \sqrt{\frac{\gamma P}{\rho}}",
        assumptions=("an ideal gas",),
        expression="sqrt(gamma_gas*pres/rho)",
        variables=(
            var("gamma_gas", r"\gamma", dimensionless=True, words=("gamma",), needs_words=True),
            var("pres", "P", "pascal"),
            var("rho", r"\rho", "kilogram / meter ** 3", words=("density",), needs_words=True),
        ),
        binding=Binding(
            asks=("speed of sound",),
            result=("meter / second",),
            inputs=(frozenset({"gamma_gas", "pres", "rho"}),),
            cues=("speed of sound",),
            excludes=("string",),
            nonnegative=True,
        ),
    ),
    formula(
        "em_wave_intensity",
        "waves",
        "Electromagnetic-wave intensity",
        "I",
        base_latex=r"I = \frac{1}{2}c\varepsilon_0 E_0^2",
        assumptions=("a sinusoidal wave in vacuum",),
        expression="c_light*epsilon_0*e_field**2/2",
        variables=(var("e_field", "E_0", "volt / meter", words=("peak", "amplitude")),),
        binding=Binding(
            asks=("intensity",),
            result=("watt / meter ** 2",),
            inputs=(frozenset({"e_field"}),),
            cues=("electromagnetic", "em wave"),
            excludes=("sound",),
            nonnegative=True,
        ),
    ),
    formula(
        "echo_distance",
        "waves",
        "Echo",
        "d",
        base_latex=r"d = \frac{v t}{2}",
        assumptions=("the sound goes to the surface and back in the time stated",),
        expression="v*t/2",
        variables=(var("v", "v", "meter / second"), var("t", "t", "second")),
        binding=Binding(
            asks=("how far", "distance", "how deep", "depth"),
            result=("meter",),
            inputs=(frozenset({"t", "v"}),),
            cues=("echo", "echoes", "sonar"),
            nonnegative=True,
        ),
    ),
    formula(
        "plane_wave_intensity",
        "waves",
        "Plane-wave intensity",
        "I",
        base_latex=r"I = \frac{P}{A}",
        assumptions=("the power is spread uniformly over the area",),
        expression="power/area",
        variables=(_POWER, _AREA),
        binding=Binding(
            asks=("intensity",),
            result=("watt / meter ** 2",),
            inputs=(frozenset({"area", "power"}),),
            cues=("plane wave",),
            excludes=("spherical", "radius", "electromagnetic"),
            nonnegative=True,
        ),
    ),
    # A point source spreads its power over a sphere: I = P/(4πr²), 6.37 mW/m² for 2 W at 5 m.
    formula(
        "point_source_intensity",
        "waves",
        "Inverse-square law",
        "I",
        base_latex=r"I = \frac{P}{4\pi r^2}",
        assumptions=("the source radiates equally in all directions, with no absorption",),
        expression="power/(4*pi*r**2)",
        variables=(
            _POWER,
            var("r", "r", "meter", words=("away", "from", "distance", "at"), needs_words=True),
        ),
        binding=Binding(
            asks=("intensity",),
            result=("watt / meter ** 2",),
            inputs=(frozenset({"power", "r"}),),
            cues=(
                "all directions",
                "uniformly",
                "isotropic",
                "point source",
                "spherical",
                "equally in every direction",
            ),
            excludes=("plane wave", "electromagnetic", "laser", "beam"),
            nonnegative=True,
        ),
    ),
    formula(
        "speed_of_sound_air",
        "waves",
        "Speed of sound in air",
        "v",
        base_latex=rf"v = 331.3\sqrt{{\frac{{T}}{{{CELSIUS_OFFSET_K}\,\mathrm{{K}}}}}}",
        assumptions=("dry air, an ideal gas",),
        expression=f"331.3*sqrt(temp/{CELSIUS_OFFSET_K})",
        variables=(var("temp", "T", "kelvin"),),
        binding=Binding(
            asks=("speed of sound", "speed", "how fast"),
            result=("meter / second",),
            inputs=(frozenset({"temp"}),),
            cues=("speed of sound", "sound travel"),
            excludes=("water", "steel", "helium", "hydrogen", "metal", "iron", "rod", "string"),
            nonnegative=True,
        ),
    ),
    # A wave's speed is fλ, and a distance at that speed takes d/(fλ).
    formula(
        "wave_travel_time",
        "waves",
        "Wave speed",
        "t",
        base_latex=r"t = \frac{d}{f\lambda}",
        expression="d/(freq*wavelength)",
        variables=(
            var("freq", "f", "hertz"),
            var("wavelength", r"\lambda", "meter", words=("wavelength",), needs_words=True),
            var("d", "d", "meter", words=("travel", "distance", "go", "cover"), needs_words=True),
        ),
        binding=Binding(
            asks=("how long", "time"),
            result=("second",),
            inputs=(frozenset({"d", "freq", "wavelength"}),),
            cues=("wave",),
            nonnegative=True,
        ),
    ),
    formula(
        "em_wave_electric_field",
        "waves",
        "Electromagnetic wave",
        "E",
        base_latex=r"E = cB",
        assumptions=("a plane wave in vacuum",),
        expression="c_light*b_field",
        variables=(_FIELD_B,),
        binding=Binding(
            asks=("electric field",),
            result=("volt / meter",),
            inputs=(frozenset({"b_field"}),),
            cues=("electromagnetic wave",),
            nonnegative=True,
        ),
    ),
    formula(
        "em_wave_magnetic_field",
        "waves",
        "Electromagnetic wave",
        "B",
        base_latex=r"B = \frac{E}{c}",
        assumptions=("a plane wave in vacuum",),
        expression="e_field/c_light",
        variables=(_FIELD_E,),
        binding=Binding(
            asks=("magnetic field",),
            result=("tesla",),
            inputs=(frozenset({"e_field"}),),
            cues=("electromagnetic wave",),
            nonnegative=True,
        ),
    ),
    formula(
        "poynting_magnitude",
        "waves",
        "Poynting vector",
        "S",
        base_latex=r"S = \frac{EB}{\mu_0}",
        assumptions=("perpendicular fields",),
        expression="e_field*b_field/mu_0",
        variables=(_FIELD_E, _FIELD_B),
        binding=Binding(
            asks=("poynting magnitude",),
            result=("watt / meter ** 2",),
            inputs=(frozenset({"b_field", "e_field"}),),
            cues=("poynting",),
            nonnegative=True,
        ),
    ),
    formula(
        "rod_wave_speed",
        "waves",
        "Longitudinal speed in a thin rod",
        "v",
        base_latex=r"v = \sqrt{\frac{Y}{\rho}}",
        assumptions=("a thin rod",),
        expression="sqrt(young_modulus/rho)",
        variables=(
            var("young_modulus", "Y", "pascal", words=("young",), needs_words=True),
            _DENSITY,
        ),
        binding=Binding(
            asks=("wave speed", "speed"),
            result=("meter / second",),
            inputs=(frozenset({"rho", "young_modulus"}),),
            cues=("young",),
            nonnegative=True,
        ),
    ),
    formula(
        "shear_wave_speed",
        "waves",
        "Shear-wave speed",
        "v",
        base_latex=r"v = \sqrt{\frac{G}{\rho}}",
        assumptions=("a shear wave in bulk material",),
        expression="sqrt(shear_wave_modulus/rho)",
        variables=(
            var(
                "shear_wave_modulus",
                "G",
                "pascal",
                words=("shear modulus",),
                needs_words=True,
            ),
            _DENSITY,
        ),
        binding=Binding(
            asks=("shear-wave speed", "wave speed"),
            result=("meter / second",),
            inputs=(frozenset({"rho", "shear_wave_modulus"}),),
            cues=("shear-wave", "shear wave"),
            nonnegative=True,
        ),
    ),
    formula(
        "sound_level",
        "waves",
        "Sound-intensity level",
        r"\beta",
        base_latex=r"\beta = 10\log_{10}\frac{I}{I_0}",
        expression="10*log(intensity/i_ref)/log(10)",
        variables=(
            var(
                "intensity",
                "I",
                "watt / meter ** 2",
                words=("intensity",),
                needs_words=True,
            ),
            var(
                "i_ref",
                "I_0",
                "watt / meter ** 2",
                words=("reference",),
                # A sound level in dB is measured against the threshold of
                # hearing by definition, so naming it names I₀.
                implied=(
                    ("threshold of hearing", 1.0e-12),
                    ("hearing threshold", 1.0e-12),
                    ("decibel", 1.0e-12),
                    ("decibels", 1.0e-12),
                    ("sound level", 1.0e-12),
                    ("intensity level", 1.0e-12),
                    ("in db", 1.0e-12),
                ),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("sound level", "intensity level"),
            result=("dimensionless",),
            inputs=(frozenset({"i_ref", "intensity"}),),
            cues=("decibel", "sound level", "intensity level", "in db"),
            shown_unit="dB",
        ),
    ),
    formula(
        "radiation_pressure_absorbed",
        "waves",
        "Radiation pressure",
        "P",
        base_latex=r"P = \frac{I}{c}",
        assumptions=("the surface absorbs the wave",),
        expression="intensity/c_light",
        variables=(var("intensity", "I", "watt / meter ** 2"),),
        binding=Binding(
            asks=("radiation pressure", "pressure"),
            result=("pascal",),
            inputs=(frozenset({"intensity"}),),
            cues=("radiation pressure",),
            excludes=("reflected", "reflection"),
            nonnegative=True,
        ),
    ),
    formula(
        "radiation_pressure_reflected",
        "waves",
        "Radiation pressure",
        "P",
        base_latex=r"P = \frac{2I}{c}",
        assumptions=("the surface reflects the wave",),
        expression="2*intensity/c_light",
        variables=(var("intensity", "I", "watt / meter ** 2"),),
        binding=Binding(
            asks=("radiation pressure", "pressure"),
            result=("pascal",),
            inputs=(frozenset({"intensity"}),),
            cues=("radiation pressure",),
            excludes=("absorbed", "absorption"),
            nonnegative=True,
        ),
    ),
    formula(
        "bulk_sound_speed",
        "waves",
        "Speed of sound from the bulk modulus",
        "v",
        base_latex=r"v = \sqrt{\frac{B}{\rho}}",
        expression="sqrt(bulk_modulus/rho)",
        variables=(
            var("bulk_modulus", "B", "pascal", words=("bulk",), needs_words=True),
            var("rho", r"\rho", "kilogram / meter ** 3", words=("density",), needs_words=True),
        ),
        binding=Binding(
            asks=("speed of sound",),
            result=("meter / second",),
            inputs=(frozenset({"bulk_modulus", "rho"}),),
            cues=("bulk",),
            nonnegative=True,
        ),
    ),
    # Light and radio waves travel at c: lambda = c / f in a vacuum; in glass it is c/(nf).
    formula(
        "em_wavelength",
        "waves",
        "Wave equation",
        r"\lambda",
        base_latex=r"\lambda = \frac{c}{f}",
        assumptions=("an electromagnetic wave in vacuum or air",),
        expression="c_light/freq",
        variables=(var("freq", "f", "hertz"),),
        binding=Binding(
            asks=("wavelength",),
            result=("meter",),
            inputs=(frozenset({"freq"}),),
            excludes=("refractive index", "index of refraction"),
            cues=(
                "radio",
                "light",
                "electromagnetic",
                "microwave",
                "x-ray",
                "infrared",
                "ultraviolet",
                "broadcasts",
            ),
            nonnegative=True,
        ),
    ),
    # f = v/lambda with v = d/t: a wave's speed from how far it travels.
    formula(
        "wave_frequency_from_travel",
        "waves",
        "Wave equation",
        "f",
        base_latex=r"f = \frac{v}{\lambda} = \frac{d}{t\,\lambda}",
        expression="d/(t*wavelength)",
        variables=(
            var("d", "d", "meter", words=("travels", "travel", "moves", "covers", "goes")),
            var("t", "t", "second"),
            var("wavelength", r"\lambda", "meter", words=("wavelength",), needs_words=True),
        ),
        binding=Binding(
            asks=("frequency",),
            result=("hertz",),
            inputs=(frozenset({"d", "t", "wavelength"}),),
            cues=("travels", "travel", "moves", "covers"),
            nonnegative=True,
        ),
    ),
    # L2 = L1 + 10 log10(I2/I1): each tenfold in intensity adds 10 dB.
    formula(
        "sound_level_from_ratio",
        "waves",
        "Decibel scale",
        "L_2",
        base_latex=r"L_2 = L_1 + 10\log_{10}\frac{I_2}{I_1}",
        expression="level + 10*log(ratio)/log(10)",
        variables=(
            var(
                "level",
                "L_1",
                "dimensionless",
                words=("db", "decibel", "decibels"),
                needs_words=True,
            ),
            var("ratio", r"\frac{I_2}{I_1}", "dimensionless", words=("times",), needs_words=True),
        ),
        binding=Binding(
            asks=("level", "sound level", "intensity level", "loudness", "how loud"),
            result=("dimensionless",),
            inputs=(frozenset({"level", "ratio"}),),
            cues=("db", "decibel", "decibels"),
            excludes=("quieter", "less intense", "as intense as", "fewer"),
            shown_unit="dB",
        ),
    ),
)
