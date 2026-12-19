# ruff: noqa: RUF001 -- textbook formulas use multiplication signs and subscripts.
"""One element's share of a compound: its mass, its atoms or its moles in a sample.

Each row asks about the element a question names ("the oxygen in 10 g of water"), never the
whole compound: the water's own mass or formula units are another law's answer.
"""

from __future__ import annotations

from app.modules.chemistry.formula_record import FormulaLaw, law

ELEMENT_LAWS: tuple[FormulaLaw, ...] = (
    law(
        "element_mass",
        "amounts",
        "Mass of an element in a sample",
        "m(X) = m × nA(X) / M",
        "Mass of the element",
        ("m({target})", "g"),
        "sample_mass*count*atomic_mass/molar_mass",
        (
            ("sample_mass", "m({formula})", "g"),
            ("count", "atoms of {target} in {formula}", ""),
            ("atomic_mass", "A({target})", "g/mol"),
            ("molar_mass", "M({formula})", "g/mol"),
        ),
        "m({target}) = ({sample_mass})({count})({atomic_mass}) / {molar_mass}",
    ),
    # "How many oxygen atoms are in 2.0 mol of CO2?" counts the oxygen, not every atom.
    law(
        "element_atoms",
        "amounts",
        "Avogadro relation",
        "N(X) = n × (X atoms per formula unit) × Nₐ",
        "Number of atoms of the element, N",
        ("N({target})", "atoms"),
        "moles*count*N_A",
        (("moles", "n({formula})", "mol"), ("count", "{target} atoms per {formula}", "")),
        "N({target}) = ({moles}) × ({count.value} {target} atoms per {formula}) × ({N_A})",
    ),
    # "How many moles of oxygen atoms are in 2.0 mol of H2SO4?" is an amount, 8.0 mol.
    law(
        "element_moles",
        "amounts",
        "Moles of an element in a compound",
        "n(X) = n × (X atoms per formula unit)",
        "Amount of the element, n",
        ("n({target})", "mol"),
        "moles*count",
        (("moles", "n({formula})", "mol"), ("count", "{target} atoms per {formula}", "")),
        "n({target}) = ({moles}) × ({count.value} {target} atoms per {formula})",
    ),
    # "What mass of oxygen is in 1 mol of water?" is the oxygen's 16 g, never the water's 18 g
    # (live QA, 2026-12-18: the law binder read the water alone and checked 18 g).
    law(
        "element_mass_moles",
        "amounts",
        "Mass of an element in a compound",
        "m(X) = n × (X atoms per formula unit) × A(X)",
        "Mass of the element",
        ("m({target})", "g"),
        "moles*count*atomic_mass",
        (
            ("moles", "n({formula})", "mol"),
            ("count", "{target} atoms per {formula}", ""),
            ("atomic_mass", "A({target})", "g/mol"),
        ),
        "m({target}) = ({moles}) × ({count.value} {target} atoms per {formula}) × ({atomic_mass})",
    ),
)
