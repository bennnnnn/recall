"""Verified waves operations."""

from __future__ import annotations

from app.services.law_binding.spec import Binding, FormulaSpec, FormulaVariant, formula, var
from app.services.law_binding.words import implied_value
from app.services.units import CELSIUS_OFFSET_K

# How the words put a standing wave's ends, as a class, read once for the resonance law and
# the waves extractor alike (``standing_mode_factor``). Ends named together ("ends", "each
# end", "both ends", "an open pipe") are alike, whatever they are called: a half-wave
# resonator, f_n = n v / 2L. A wording that names one end apart from the other ("closed at one
# end", "one end fixed and the other free", "half-open", "stopped", "a closed pipe") is a
# quarter-wave one, n v / 4L, odd harmonics only. A string the words say no more of is fixed
# at both ends. Both kinds of wording, or a rod clamped at its middle (alike ends, odd
# harmonics, a table this law does not hold), are no answer. Whole words only: "free end"
# said "free ends" once gave a rod with free ends 1041.67 Hz for 2083.33 Hz (review of #2819);
# only the literal "closed pipe" once gave the quarter wave, 283 Hz for 141.7 Hz (#2782).
# An end named apart from the other: closed, open, free or loose. A fixed, tied or clamped
# end is a node, as a string's other end over a pulley or on a vibrator still is: "fixed at
# one end" alone is no quarter wave (review of #2819).
_END_STATE = r"(?:closed|open|free|loose|stopped)"
_ONE_END_APART = (
    rf"\b{_END_STATE}\s+(?:at|on)\s+(?:only\s+)?one\s+end\b"
    rf"|\bone\s+(?:of\s+its\s+)?end\s+(?:is\s+)?{_END_STATE}\b"
    rf"|\bone\s+{_END_STATE}\s+end\b"
    rf"|\bother\s+end\s+(?:is\s+)?{_END_STATE}\b|\b{_END_STATE}\s+at\s+the\s+other\b"
    r"|\bhalf[-\s]?open\b|\bstopped\b|(?<![-\u2013])\bclosed\s+(?:pipe|tube)s?\b"
    r"|\bclosed[-\u2013]open\b|\bopen[-\u2013]closed\b"
    r"|\b(?:closed|open)\s+at\s+(?:the|its)\s+(?:top|bottom)\b"
)
# Ends named together: "ends", "each end", "both ends", "closed-closed", an open pipe ("an
# open organ pipe", "an open-ended tube"; never "half-open" or "closed-open").
_ENDS_ALIKE = (
    r"\bends\b|\b(?:each|either)\s+end\b|\bboth\s+ends?\b"
    r"|\bclosed[-\u2013]closed\b|\bopen[-\u2013]open\b"
    r"|(?<!half[-\s])(?<![-\u2013])\bopen(?:[-\s]ended)?\s+(?:\w+\s+)?(?:pipe|tube)s?\b"
)
# A string, wire, cord or rope the words say no more of is fixed at both ends.
_STRUNG = r"\b(?:strings?|wires?|cords?|ropes?)\b"
_CLAMPED_MIDDLE = (
    r"\b(?:clamped|held|fixed|supported|gripped)\s+(?:at|in|by)\s+(?:its|the)\s+"
    r"(?:middle|centre|center|midpoint)\b"
)


def _only(found: str, unless: str) -> str:
    """A ``re:`` phrase for ``implied``: ``found`` somewhere in the words, ``unless`` nowhere."""
    return rf"re:^(?![\s\S]*(?:{unless}))[\s\S]*(?:{found})"


STANDING_ENDS: tuple[tuple[str, float], ...] = (
    (_only(_ONE_END_APART, _ENDS_ALIKE), 4.0),
    (_only(_ENDS_ALIKE, _ONE_END_APART), 2.0),
    (_only(_STRUNG, f"{_ONE_END_APART}|{_ENDS_ALIKE}"), 2.0),
)
# A mode factor 2 with odd harmonics only, which the law does not hold: no answer.
STANDING_ENDS_UNLESS: tuple[str, ...] = (f"re:{_CLAMPED_MIDDLE}",)

_MODE_FACTOR = var(
    "mode_factor",
    "mode_factor",
    dimensionless=True,
    visible=False,
    implied=STANDING_ENDS,
    implied_unless=STANDING_ENDS_UNLESS,
)


def standing_mode_factor(lower: str) -> float | None:
    """The k the lowered words' ends give (``STANDING_ENDS``); None when they say none."""
    return implied_value(_MODE_FACTOR, lower)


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
