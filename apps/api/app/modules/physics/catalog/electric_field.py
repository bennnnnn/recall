"""Verified field operations: plates, a charge in a field, qV, and Coulomb's law."""

from __future__ import annotations

from app.modules.physics.extractors.field_medium import MATERIAL_MARKER, MOVED_CHARGE_MARKER
from app.services.law_binding.spec import Binding, FormulaSpec, formula, var

SPECS: tuple[FormulaSpec, ...] = (
    # The uniform field between parallel plates.
    formula(
        "plate_field",
        "magnetism",
        "Uniform electric field",
        "E",
        base_latex=r"E = \frac{V}{d}",
        assumptions=("a uniform field between parallel plates",),
        expression="V/d",
        variables=(var("V", "V", "volt"), var("d", "d", "meter")),
        binding=Binding(
            asks=("electric field strength", "field strength", "electric field"),
            result=("volt / meter",),
            inputs=(frozenset({"V", "d"}),),
            cues=("plate",),
            nonnegative=True,
        ),
    ),
    formula(
        "field_force_on_charge",
        "magnetism",
        "Electric force on a charge",
        "F",
        base_latex="F = qE",
        expression="Q*e_field",
        variables=(
            var("Q", "q", "coulomb", fallback="particle_charge"),
            var("e_field", "E", "volt / meter"),
        ),
        binding=Binding(
            asks=("force",),
            result=("newton",),
            inputs=(frozenset({"Q", "e_field"}),),
            cues=("field",),
        ),
    ),
    formula(
        "charge_energy",
        "magnetism",
        "Energy of a charge through a potential difference",
        "W",
        base_latex="W = qV",
        expression="Q*V",
        variables=(var("Q", "q", "coulomb", fallback="particle_charge"), var("V", "V", "volt")),
        binding=Binding(
            asks=("kinetic energy", "work done", "energy", "work"),
            result=("joule",),
            inputs=(frozenset({"Q", "V"}),),
            cues=(
                "accelerated through",
                "moved through",
                "through a potential",
                "potential difference",
            ),
        ),
    ),
    formula(
        "electric_energy_density",
        "magnetism",
        "Electric energy density",
        "u_E",
        base_latex=r"u_E = \frac{1}{2}\varepsilon_0 E^2",
        expression="epsilon_0*e_field**2/2",
        variables=(var("e_field", "E", "volt / meter"),),
        binding=Binding(
            asks=("energy density", "electric energy density"),
            result=("joule / meter ** 3",),
            inputs=(frozenset({"e_field"}),),
            cues=("electric",),
            excludes=("magnetic", MATERIAL_MARKER),
            nonnegative=True,
        ),
    ),
    # The field of a point charge, by Coulomb's law.
    formula(
        "point_charge_field",
        "magnetism",
        "Coulomb's law",
        "E",
        base_latex=r"E = \frac{k_e q}{r^2}",
        expression="k_e*Q/r**2",
        variables=(
            var("Q", "q", "coulomb", fallback="particle_charge"),
            var("r", "r", "meter"),
        ),
        binding=Binding(
            asks=("electric field strength", "field strength", "electric field"),
            result=("volt / meter",),
            inputs=(frozenset({"Q", "r"}),),
            cues=("point charge", "charge"),
            excludes=("plate", "dipole", MATERIAL_MARKER, MOVED_CHARGE_MARKER),
            nonnegative=True,
        ),
    ),
    formula(
        "electric_force",
        "magnetism",
        "Coulomb's law",
        "F_e",
        base_latex="F_e = k_e \\frac{\\lvert q_1q_2\\rvert}{r^2}",
        variables=(
            var("q1", "q_1", "coulomb"),
            var("q2", "q_2", "coulomb"),
            var("r", "r", "meter"),
            # The constant a question states ("k = 9.0e9 N·m²/C²"), which its answer uses.
            var("k_coulomb", "k_e", "newton * meter ** 2 / coulomb ** 2"),
        ),
    ),
)
