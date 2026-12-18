"""The data's precision: the fewest significant figures among the values the solver read.

"Give the answer to the correct number of significant figures" asks the precision a class
grades: that of the measured values the answer is worked from. Only the values a solve bound
count, each as the question wrote it ("1.20 s" is three figures): a list's "1.", a part's
"Question 2", a count of resistors and a formula's "1/2" are no data, and read as data they
showed a checked 3.62 m/s as "4 m/s" (review of #2604).

A gas law's card keeps these figures unasked (``graded_in_figures``; owner, 2026-12-03): a
chemistry class teaches the gases, and grades 48.9 g/mol, never the rule's 48.94. Its
temperatures are absolute, so a Celsius reading counts as the kelvin value it becomes, as
chemistry counts one (``chemistry.sig_figs``): 25 °C is 298 K, three figures.
"""

from __future__ import annotations

import math
import re

from app.modules.physics.accounting import param_readings
from app.modules.physics.ask import asked_dimensions
from app.modules.physics.catalog import formula_spec
from app.modules.physics.givens import Given, scan_givens
from app.modules.physics.schemas import PhysicsIntent
from app.services.stem.latex_markup import without_markup
from app.services.stem.rounding_rule import (
    Precision,
    graded_figures,
    kelvin_figures,
    mantissa_figures,
    written_figures,
)
from app.services.units import CELSIUS_OFFSET_K


def graded_law(op: str | None) -> bool:
    """A law whose card keeps its data's significant figures (the module docstring)."""
    spec = formula_spec(op or "")
    return spec is not None and spec.graded_in_figures


def data_figures(intent: PhysicsIntent | None, question: str, *, graded: bool) -> int:
    """The figures "the correct number of significant figures" is on this solve, and a graded
    law's card keeps unasked: kept between two and four, as chemistry keeps them."""
    figures = bound_figures(intent, question, graded=graded)
    return graded_figures(figures) if graded and figures else figures


def own_card_precision(question: str) -> Precision | None:
    """The model's own card on a physics turn: the data's figures when the turn read a graded
    law in ``question`` (never read here), else None, the rule's."""
    from app.modules.physics.extract import kept_physics_intent

    intent = kept_physics_intent(question)
    if intent is None or intent.physics_op is None:
        figures = _gas_figures(question)  # no law read: a gas law's, by the question's words
    elif graded_law(intent.physics_op):
        figures = data_figures(intent, question, graded=True)
    else:
        return None
    return Precision(figures=figures) if figures else None


# A gas the question names, and its pressure or volume: a gas law's question.
_GAS = re.compile(r"\bgas(?:es)?\b|\b(?:boyle|charles|gay-lussac|avogadro)'?s?\s+law\b", re.I)
_GAS_DIMENSIONS = frozenset({"[length]^3", "[length]^-1 * [mass]^1 * [time]^-2"})
# What a gas law solves for: a volume, a pressure, a temperature or an amount.
_GAS_UNKNOWNS = _GAS_DIMENSIONS | {"[temperature]^1", "[substance]^1"}


def _gas_figures(question: str) -> int:
    """A gas law's data's figures, graded, when the turn read no law at all: "a gas occupies
    2.5 L at 27 C and 1 atm" was solved by the model alone, and its own card kept 1.67 L, the
    rule's, where the gas law's figures give 1.7 L (STEM live QA, 2026-12-17). 0 for a
    question of no gas, one stating no pressure or volume, or one asking what no gas law
    solves for (a ball's speed through a gas-filled chamber; review of #3116)."""
    text = without_markup(question)
    asked = asked_dimensions(text)
    if _GAS.search(text) is None or not asked or not set(asked) <= _GAS_UNKNOWNS:
        return 0
    givens = [given for given in scan_givens(text) if given.unit and given.si is not None]
    if not any(str(given.dimension) in _GAS_DIMENSIONS for given in givens):
        return 0
    counts = [figures for given in givens if (figures := _graded_count(text, given))]
    return graded_figures(min(counts)) if counts else 0


def _graded_count(text: str, given: Given) -> int:
    """A given's figures as a gas law counts them (``bound_figures``), 0 for none."""
    digits = text[given.start : given.end].replace(",", "").lstrip("+-\u2212")
    if _celsius(given.value, given.si):
        return kelvin_figures(given.si or 0.0, digits)  # 1 °C is 274 K, a reading
    return 0 if digits == "1" else mantissa_figures(digits)


def bound_figures(intent: PhysicsIntent | None, question: str, *, graded: bool = False) -> int:
    """The fewest figures a measured value the solve read is written to, 0 for none.
    ``graded``: a gas law's, read as chemistry reads its data (``chemistry.card_figures``):
    its temperatures are absolute, so a Celsius reading counts its kelvin value's figures,
    and "1 atm" or "1 mol" defines the state it speaks of and limits nothing."""
    if intent is None:
        return 0
    # The question as written: a reading normalizes "1.20 s" to "1.2 s" and loses a figure.
    text = without_markup(question)
    bound = [(dimension, si) for dimension, si in param_readings(intent) if si is not None]
    counts = []
    for given in scan_givens(text):
        if not given.unit or given.si is None:
            continue
        # By size: a solve stores a direction as a sign ("decelerates at 2.0 m/s²" is -2.0),
        # as the bound-value check does (``accounting._bound``).
        if not any(
            dimension == given.dimension
            and si is not None
            and given.si is not None
            and math.isclose(abs(si), abs(given.si), rel_tol=1e-9, abs_tol=1e-15)
            for dimension, si in bound
        ):
            continue
        literal = text[given.start : given.end].replace(",", "")
        # Graded, a whole number's zeros count, as chemistry counts them: 300 K is three figures,
        # as 27 °C is (review of #2743); ungraded, "3000" may hold places only.
        figures = _graded_count(text, given) if graded else written_figures(literal)
        if figures:
            counts.append(figures)
    return min(counts, default=0)


def _celsius(value: float, si: float | None) -> bool:
    """A reading in degrees Celsius: its kelvin value is 273.15 above it."""
    return si is not None and math.isclose(si - value, CELSIUS_OFFSET_K, abs_tol=1e-9)
