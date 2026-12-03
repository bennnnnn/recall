"""Whether one sentence of a question asks something: the one rule physics counts a question's
asks by (``parts``) and splits it into parts by (``split_parts``).

The splitter's copy had neither of the 2026-11-20 fixes (structure audit S1-4): a check of the
student's own answer ("Is that right?") and a line of values only ("c = 385 J/kg °C?") ask
nothing, whatever mark ends them.
"""

from __future__ import annotations

import re

from app.services.law_binding.ask import ASK_VERBS
from app.services.stem.student_claim import CHECK_ONLY

_A_WORD = re.compile(r"[^\W\d_]")


def asks_something(sentence: str) -> bool:
    """The sentence asks: it ends with "?" or holds an ask verb, but is neither a check of the
    student's own answer nor only given values (the module docstring)."""
    if CHECK_ONLY.match(sentence) or states_only_values(sentence):
        return False
    return sentence.rstrip().endswith("?") or ASK_VERBS.search(sentence) is not None


def states_only_values(sentence: str) -> bool:
    """The sentence is only given values, labels and units: "c = 385 J/kg °C?" asks nothing,
    whatever mark ends it. The owner's "How much heat is lost by a copper bar … 40 °C? c =
    385 J/kg °C?" read as two asks, so the model wrote it and carded 46200 J for the
    verified -46200 J (2026-11-20)."""
    from app.modules.physics.extractors.assignments import strip_param_assignments
    from app.modules.physics.extractors.written_unit import written_unit
    from app.modules.physics.givens import scan_givens

    text = strip_param_assignments(sentence)
    for given in sorted(scan_givens(text), key=lambda given: -given.start):
        unit = written_unit(text, given.end)
        end = text.find(unit, given.end) + len(unit) if unit else given.end
        text = text[: given.start] + text[end:]
    return _A_WORD.search(text) is None
