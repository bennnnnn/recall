"""Verified magnetism operations."""

from __future__ import annotations

import re

from app.services.law_binding.spec import Binding, FormulaSpec, FormulaVariant, formula, var

# A field into or out of the page, and the charge's sign as its words give it.
_INTO = re.compile(r"\binto\s+(?:the\s+)?(?:page|paper|screen|plane|board|diagram)\b")
_OUT_OF = re.compile(r"\bout\s+of\s+(?:the\s+)?(?:page|paper|screen|plane|board|diagram)\b")
# A charge in coulombs, its sign the one written before it: "-2 μc", "2e-6 c", "3 x 10^-6 c"
# (or with a times sign).
_COULOMBS = (
    r"\d[\d.]*(?:\s*(?:[\u00d7x*]\s*10\s*\^?|e)\s*[-+\u2212]?\d+)?\s*(?:[μµunpm]?c|coulombs?)\b"
)
_NEGATIVE = re.compile(
    r"\belectrons?\b|\bnegative(?:ly)?\b|\banti-?protons?\b"
    rf"|(?<![\w.^])[-\u2212]\s*{_COULOMBS}"
)
_POSITIVE = re.compile(
    r"\bprotons?\b|\balpha\b|\bpositrons?\b|\bpositive(?:ly)?\b"
    rf"|(?<![\w.\u2212-])(?<![-\u2212]\s){_COULOMBS}"
)


def turning_sense(lower: str) -> float | None:
    """Which way a charge goes round in a field, as its picture turns: 1.0 anticlockwise,
    -1.0 clockwise, as the page sees it. A positive charge in a field into the page turns
    anticlockwise (F = qv cross B); a negative one, or a field out of it, the other way. With
    no page direction stated, any sense is some field's and the picture turns
    anticlockwise; a stated direction with a charge of no known sign (or both signs, or
    both directions) has none."""
    into, out = _INTO.search(lower) is not None, _OUT_OF.search(lower) is not None
    if not into and not out:
        return 1.0
    negative, positive = _NEGATIVE.search(lower) is not None, _POSITIVE.search(lower) is not None
    if into == out or negative == positive:
        return None
    return 1.0 if into != negative else -1.0


_SENTENCE = re.compile(r"[^.?!;]+")
_CURRENT_WORDS = re.compile(r"\bcurrents?\b|\bflows?\b|\bflowing\b|\bcarr(?:y|ies|ying)\b")


def current_sense(lower: str) -> float | None:
    """Which way a wire's current runs as its picture sees it end-on: 1.0 out of the page,
    -1.0 into it. A page direction said of the current ("a current flows into the page")
    sets it; with none stated the picture shows it out of the page, and one said of
    anything else (a field at a point), or both directions, gives no picture."""
    senses = set()
    for sentence in _SENTENCE.findall(lower):
        into, out = _INTO.search(sentence) is not None, _OUT_OF.search(sentence) is not None
        if not into and not out:
            continue
        if into == out or _CURRENT_WORDS.search(sentence) is None or "field" in sentence:
            return None
        senses.add(-1.0 if into else 1.0)
    if len(senses) > 1:
        return None
    return senses.pop() if senses else 1.0


# Drawn only, never a value of the law: which way the path's picture turns.
_TURNING = var("turning", "turning", dimensionless=True, visible=False, implied_by=turning_sense)

SPECS: tuple[FormulaSpec, ...] = (
    formula(
        "magnetic_force_wire",
        "magnetism",
        "Magnetic force on a wire",
        "F",
        base_latex="F = BIL",
        assumptions=("current is perpendicular to the field",),
        variants=(
            FormulaVariant(
                present=frozenset({"angle"}),
                latex=r"F = BIL\sin\theta",
                assumptions=(),
            ),
        ),
        variables=(
            var("I", "I", "ampere"),
            var("angle", r"\theta", dimensionless=True),
            var("b_field", "B", "tesla"),
            var("wire_L", "L", "meter"),
        ),
    ),
    formula(
        "magnetic_force_charge",
        "magnetism",
        "Lorentz magnetic-force law",
        "F",
        base_latex="F = qvB",
        assumptions=("velocity is perpendicular to the field",),
        variants=(
            FormulaVariant(
                present=frozenset({"angle"}),
                latex=r"F = qvB\sin\theta",
                assumptions=(),
            ),
        ),
        variables=(
            var("Q", "q", "coulomb"),
            var("angle", r"\theta", dimensionless=True),
            var("b_field", "B", "tesla"),
            var("v", "v", "meter / second"),
        ),
    ),
    formula(
        "magnetic_flux",
        "magnetism",
        "Magnetic-flux formula",
        "\\Phi",
        base_latex=r"\Phi = BA",
        assumptions=("area is perpendicular to the field",),
        variants=(
            FormulaVariant(
                present=frozenset({"angle"}),
                latex=r"\Phi = BA\cos\theta",
                assumptions=(),
            ),
        ),
        variables=(
            var("angle", r"\theta", dimensionless=True),
            var("area", "A", "meter ** 2"),
            var("b_field", "B", "tesla"),
        ),
    ),
    formula(
        "gauss_outside",
        "magnetism",
        "Gauss's law outside a sphere",
        "E",
        base_latex=r"E = k\frac{|Q|}{r^2}",
        assumptions=("spherical symmetry, outside the charge",),
        variables=(
            var("Q", "Q", "coulomb"),
            var("r", "r", "meter"),
        ),
    ),
    formula(
        "gauss_inside_shell",
        "magnetism",
        "Gauss's law inside a shell",
        "E",
        base_latex="E = 0",
        assumptions=("thin spherical shell",),
        variables=(
            var("Q", "Q", "coulomb"),
            var("r", "r", "meter"),
            var("radius_body", "R", "meter"),
        ),
    ),
    formula(
        "gauss_inside_sphere",
        "magnetism",
        "Gauss's law inside a uniform sphere",
        "E",
        base_latex=r"E = k\frac{|Q|r}{R^3}",
        assumptions=("charge is spread uniformly through the sphere",),
        variables=(
            var("Q", "Q", "coulomb"),
            var("r", "r", "meter"),
            var("radius_body", "R", "meter"),
        ),
    ),
    formula(
        "gauss_line",
        "magnetism",
        "Gauss's law for a line",
        "E",
        base_latex=r"E = \frac{2k|\lambda|}{r}",
        assumptions=("infinite straight line",),
        variables=(
            var("lambda_line", r"\lambda", "coulomb / meter"),
            var("r", "r", "meter"),
        ),
    ),
    formula(
        "gauss_plane",
        "magnetism",
        "Gauss's law for a sheet",
        "E",
        base_latex=r"E = \frac{|\sigma|}{2\epsilon_0}",
        assumptions=("infinite nonconducting sheet",),
        variables=(var("sigma_charge", r"\sigma", "coulomb / meter ** 2"),),
    ),
    formula(
        "faraday_emf",
        "magnetism",
        "Faraday's law",
        r"|\mathcal{E}|",
        base_latex=r"|\mathcal{E}| = N\frac{|\Delta\Phi|}{\Delta t}",
        assumptions=("magnitude; the minus sign is direction",),
        variables=(
            var("area", "A", "meter ** 2"),
            var("b1", "B_1", "tesla"),
            var("b2", "B_2", "tesla"),
            var("delta_flux", r"\Delta\Phi", "weber"),
            var("dt", r"\Delta t", "second"),
            var("turns", "N", dimensionless=True),
        ),
    ),
    formula(
        "electric_field",
        "magnetism",
        "Electric field of a point charge",
        "E",
        base_latex="E = k_e\\frac{\\lvert Q\\rvert}{r^2}",
        variables=(
            var("Q", "Q", "coulomb"),
            var("r", "r", "meter"),
        ),
    ),
    formula(
        "electric_potential",
        "magnetism",
        "Electric potential of a point charge",
        "V",
        base_latex="V = k_e\\frac{Q}{r}",
        variables=(
            var("Q", "Q", "coulomb"),
            var("r", "r", "meter"),
        ),
    ),
    formula(
        "electric_potential_energy",
        "magnetism",
        "Electric potential-energy equation",
        "U",
        base_latex="U = k_e\\frac{q_1q_2}{r}",
        variables=(
            var("q1", "q_1", "coulomb"),
            var("q2", "q_2", "coulomb"),
            var("r", "r", "meter"),
        ),
    ),
    formula(
        "charged_particle_radius",
        "magnetism",
        "Charged-particle magnetic radius",
        "r",
        base_latex="r = \\frac{mv}{\\lvert q\\rvert B}",
        variables=(
            var("Q", "q", "coulomb"),
            var("b_field", "B", "tesla"),
            var("m", "m", "kilogram"),
            var("v", "v", "meter / second"),
            _TURNING,
        ),
    ),
    formula(
        "motional_emf",
        "magnetism",
        "Motional-emf equation",
        "\\mathcal{E}",
        base_latex="\\mathcal{E} = BLv",
        variables=(
            var("b_field", "B", "tesla"),
            var("v", "v", "meter / second"),
            var("wire_L", "L", "meter"),
        ),
    ),
    formula(
        "magnetic_field_wire",
        "magnetism",
        "Magnetic field of a straight wire",
        "B",
        base_latex="B = \\frac{\\mu_0I}{2\\pi r}",
        variables=(
            var("I", "I", "ampere"),
            var("r", "r", "meter"),
            # Drawn only: which way the current runs, end-on (``solvers/wire_field``).
            var(
                "current_sense",
                "sense",
                dimensionless=True,
                visible=False,
                implied_by=current_sense,
            ),
        ),
    ),
    formula(
        "solenoid_field",
        "magnetism",
        "Solenoid field",
        "B",
        base_latex=r"B = \frac{\mu_0 N I}{L}",
        assumptions=("a long solenoid, field inside it",),
        expression="mu_0*turns*I/L",
        variables=(
            var("I", "I", "ampere"),
            var("L", "L", "meter"),
            var("turns", "N", dimensionless=True),
        ),
        binding=Binding(
            asks=("magnetic flux density", "magnetic field", "flux density", "field strength"),
            result=("tesla",),
            inputs=(frozenset({"I", "L", "turns"}),),
            cues=("solenoid",),
            nonnegative=True,
        ),
    ),
    formula(
        "wire_force_per_length",
        "magnetism",
        "Force per length between parallel wires",
        "F/L",
        base_latex=r"\frac{F}{L} = \frac{\mu_0 I_1 I_2}{2\pi d}",
        assumptions=("two long parallel wires",),
        expression="mu_0*i1*i2/(2*pi*wire_separation)",
        variables=(
            var("i1", "I_1", "ampere"),
            var("i2", "I_2", "ampere"),
            var(
                "wire_separation",
                "d",
                "meter",
                words=("apart", "separation", "between"),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("force per unit length", "force per meter", "force per metre"),
            result=("newton / meter",),
            inputs=(frozenset({"i1", "i2", "wire_separation"}),),
            cues=("parallel wire", "parallel wires"),
            interchangeable=("i1", "i2"),
            nonnegative=True,
        ),
    ),
    formula(
        "dipole_field_axis",
        "magnetism",
        "Electric dipole field on axis",
        "E",
        base_latex=r"E = \frac{1}{4\pi\varepsilon_0}\frac{2p}{r^3}",
        assumptions=("a point on the dipole axis, far from the charges",),
        expression="2*k_e*dipole_moment/dipole_distance**3",
        variables=(
            var(
                "dipole_moment",
                "p",
                "coulomb * meter",
                words=("dipole moment", "moment"),
                needs_words=True,
            ),
            var(
                "dipole_distance",
                "r",
                "meter",
                words=("distance", "axis"),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("electric field", "field"),
            result=("volt / meter",),
            inputs=(frozenset({"dipole_distance", "dipole_moment"}),),
            cues=("dipole",),
            excludes=("torque",),
            nonnegative=True,
        ),
    ),
    formula(
        "skin_depth",
        "magnetism",
        "Skin depth",
        r"\delta",
        base_latex=r"\delta = \frac{1}{\sqrt{\pi f \mu_0 \sigma}}",
        assumptions=("a good nonmagnetic conductor",),
        expression="1/sqrt(pi*freq*mu_0*conductivity)",
        variables=(
            var("freq", "f", "hertz", words=("frequency",), needs_words=True),
            var(
                "conductivity",
                r"\sigma",
                "siemens / meter",
                words=("conductivity",),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("skin depth",),
            result=("meter",),
            inputs=(frozenset({"conductivity", "freq"}),),
            cues=("skin depth", "skin effect"),
            excludes=("relative permeability", "resistivity"),
            nonnegative=True,
        ),
    ),
    formula(
        "skin_depth_resistivity",
        "magnetism",
        "Skin depth",
        r"\delta",
        base_latex=r"\delta = \sqrt{\frac{\rho}{\pi f \mu_0}}",
        assumptions=("a good nonmagnetic conductor",),
        expression="sqrt(resistivity/(pi*freq*mu_0))",
        variables=(
            var("freq", "f", "hertz", words=("frequency",), needs_words=True),
            var(
                "resistivity",
                r"\rho",
                "ohm * meter",
                words=("resistivity",),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("skin depth",),
            result=("meter",),
            inputs=(frozenset({"freq", "resistivity"}),),
            cues=("skin depth", "skin effect"),
            excludes=("conductivity", "relative permeability"),
            nonnegative=True,
        ),
    ),
    formula(
        "skin_depth_permeability",
        "magnetism",
        "Skin depth",
        r"\delta",
        base_latex=r"\delta = \frac{1}{\sqrt{\pi f \mu_0 \mu_r \sigma}}",
        assumptions=("a good conductor of stated relative permeability",),
        expression="1/sqrt(pi*freq*mu_0*relative_permeability*conductivity)",
        variables=(
            var("freq", "f", "hertz", words=("frequency",), needs_words=True),
            var(
                "conductivity",
                r"\sigma",
                "siemens / meter",
                words=("conductivity",),
                needs_words=True,
            ),
            var(
                "relative_permeability",
                r"\mu_r",
                dimensionless=True,
                words=("relative permeability", "relative"),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("skin depth",),
            result=("meter",),
            inputs=(frozenset({"conductivity", "freq", "relative_permeability"}),),
            cues=("skin depth", "skin effect"),
            nonnegative=True,
        ),
    ),
    formula(
        "loop_magnetic_field",
        "magnetism",
        "Magnetic field at the center of a loop",
        "B",
        base_latex=r"B = \frac{\mu_0 I}{2R}",
        assumptions=("the point is at the center of a single circular loop",),
        expression="mu_0*I/(2*r)",
        variables=(
            var("I", "I", "ampere"),
            var("r", "R", "meter", words=("radius",), needs_words=True),
        ),
        binding=Binding(
            asks=("magnetic field", "flux density"),
            result=("tesla",),
            inputs=(frozenset({"I", "r"}),),
            cues=("circular loop", "current loop"),
            excludes=("solenoid", "toroid", "straight wire", "long wire"),
            nonnegative=True,
        ),
    ),
    formula(
        "toroid_field",
        "magnetism",
        "Magnetic field inside a toroid",
        "B",
        base_latex=r"B = \frac{\mu_0 N I}{2\pi r}",
        assumptions=("the field is inside a tightly wound toroid",),
        expression="mu_0*turns*I/(2*pi*r)",
        variables=(
            var("turns", "N", dimensionless=True),
            var("I", "I", "ampere"),
            var("r", "r", "meter", words=("radius",), needs_words=True),
        ),
        binding=Binding(
            asks=("magnetic field", "flux density"),
            result=("tesla",),
            inputs=(frozenset({"I", "r", "turns"}),),
            cues=("toroid",),
            nonnegative=True,
        ),
    ),
    formula(
        "solenoid_inductance",
        "magnetism",
        "Solenoid self-inductance",
        "L",
        base_latex=r"L = \frac{\mu_0 N^2 A}{\ell}",
        assumptions=("a long solenoid in air",),
        expression="mu_0*turns**2*area/solenoid_length",
        variables=(
            var("turns", "N", dimensionless=True),
            var(
                "area",
                "A",
                "meter ** 2",
                words=("area", "cross-section", "cross sectional"),
                needs_words=True,
            ),
            var(
                "solenoid_length",
                r"\ell",
                "meter",
                words=("length", "long"),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("inductance", "self-inductance", "self inductance"),
            result=("henry",),
            inputs=(frozenset({"area", "solenoid_length", "turns"}),),
            cues=("solenoid",),
            excludes=("mutual",),
            nonnegative=True,
        ),
    ),
    formula(
        "cyclotron_frequency",
        "magnetism",
        "Cyclotron frequency",
        "f",
        base_latex=r"f = \frac{qB}{2\pi m}",
        assumptions=("the frequency of revolution, not the angular frequency",),
        expression="Q*b_field/(2*pi*m)",
        variables=(
            var("Q", "q", "coulomb", fallback="particle_charge"),
            var("b_field", "B", "tesla"),
            var("m", "m", "kilogram", fallback="particle_mass"),
        ),
        binding=Binding(
            asks=("cyclotron frequency", "frequency"),
            result=("hertz",),
            inputs=(frozenset({"Q", "b_field", "m"}),),
            cues=("cyclotron",),
            excludes=("angular",),
            nonnegative=True,
        ),
    ),
    formula(
        "hall_voltage",
        "magnetism",
        "Hall voltage",
        "V_H",
        base_latex=r"V_H = \frac{IB}{n e t}",
        assumptions=("the carriers of one sign drift across the strip",),
        expression="I*b_field/(number_density*e_charge*thickness)",
        variables=(
            var("I", "I", "ampere"),
            var("b_field", "B", "tesla"),
            var("number_density", "n", "1 / meter ** 3", words=("density",), needs_words=True),
            var("thickness", "t", "meter", words=("thick", "thickness"), needs_words=True),
        ),
        binding=Binding(
            asks=("hall voltage", "voltage"),
            result=("volt",),
            inputs=(frozenset({"I", "b_field", "number_density", "thickness"}),),
            cues=("hall",),
            nonnegative=True,
        ),
    ),
    formula(
        "magnetic_energy_density",
        "magnetism",
        "Magnetic energy density",
        "u_B",
        base_latex=r"u_B = \frac{B^2}{2\mu_0}",
        expression="b_field**2/(2*mu_0)",
        variables=(var("b_field", "B", "tesla"),),
        binding=Binding(
            asks=("energy density", "magnetic energy density"),
            result=("joule / meter ** 3",),
            inputs=(frozenset({"b_field"}),),
            cues=("magnetic",),
            excludes=("electric",),
            nonnegative=True,
        ),
    ),
    formula(
        "magnetic_moment",
        "magnetism",
        "Magnetic moment of a current loop",
        r"\mu",
        base_latex=r"\mu = IA",
        expression="loop_current*loop_area",
        variables=(
            var("loop_current", "I", "ampere", words=("current",), needs_words=True),
            var("loop_area", "A", "meter ** 2", words=("area",), needs_words=True),
        ),
        binding=Binding(
            asks=("magnetic moment",),
            result=("ampere * meter ** 2",),
            inputs=(frozenset({"loop_area", "loop_current"}),),
            cues=("magnetic moment",),
            nonnegative=True,
        ),
    ),
    formula(
        "magnetic_moment_torque",
        "magnetism",
        "Torque on a magnetic moment",
        r"\tau",
        base_latex=r"\tau = \mu B\sin\theta",
        assumptions=("the angle between the moment and the field is stated",),
        expression="moment*b_field*sin(angle)",
        variables=(
            var(
                "moment",
                r"\mu",
                "ampere * meter ** 2",
                words=("magnetic moment",),
                needs_words=True,
            ),
            var("b_field", "B", "tesla", words=("field",), needs_words=True),
            var(
                "angle",
                r"\theta",
                dimensionless=True,
                words=("angle", "degree", "degrees"),
                needs_words=True,
            ),
        ),
        binding=Binding(
            asks=("torque",),
            result=("newton * meter",),
            inputs=(frozenset({"angle", "b_field", "moment"}),),
            cues=("magnetic moment",),
            nonnegative=True,
        ),
    ),
    # The magnetic force on a moving charge, F = qvB sin(theta).
    formula(
        "charge_magnetic_force",
        "magnetism",
        "Magnetic force on a moving charge",
        "F",
        base_latex=r"F = q v B",
        assumptions=("the velocity is perpendicular to the field",),
        expression="Q*v*b_field",
        variables=(
            var("Q", "q", "coulomb", fallback="particle_charge"),
            var("v", "v", "meter / second"),
            var("b_field", "B", "tesla"),
        ),
        binding=Binding(
            asks=("magnetic force", "force"),
            result=("newton",),
            inputs=(frozenset({"Q", "v", "b_field"}),),
            cues=("perpendicular", "right angles"),
            nonnegative=True,
        ),
    ),
)
