"""Sample a single capacitor's voltage from the same RC law used by the solver."""

from __future__ import annotations

import math
import re

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.catalog import formula_spec
from app.modules.physics.catalog.capacitors import starts_empty
from app.modules.physics.expression import evaluate
from app.modules.physics.extractors.circuits import names_another_part
from app.modules.physics.scene_drawing.describe import conditional_setup
from app.modules.physics.scene_drawing.relation_graph import relation_plot
from app.modules.physics.scene_drawing.relation_laws import Curve, axis
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.unread import unread_in_request

_AXES = re.compile(
    r"\b(?:voltage|potential difference|V(?:_?C)?)\s*"
    r"(?:[-\u2013]|versus|vs\.?|against|as a function of)\s*(?:time|t)\b",
    re.I,
)
_COMPLEX = re.compile(
    r"\b(?:not|never|instead|then|another|parallel|second capacitor|capacitors|resistors|"
    r"across (?:the )?resistor|(?:constant|steady) current|current source|alternating|"
    r"open(?:s|ed)?|disconnect\w*|AC|sinusoidal|"
    r"switches|revers\w*|leak\w*|variable|partially|half[- ]charged)\b",
    re.I,
)
# "Supply voltage against time", "the resistor's voltage": another part's voltage.
_OTHER_PART = re.compile(
    r"\b(?:supply|source|battery|resistor)(?:['\u2019]?s)?\s+(?:voltage|potential difference)\s*"
    r"(?:[-\u2013]|versus|vs\.?|against|as a function of)",
    re.I,
)
# A time axis drawn "from 0 to 2 s" is the curve "for 2 s": its start is the axis's own zero.
_FROM_ZERO = re.compile(
    r"\bfrom\s+(?:t\s*=\s*)?(?:0(?:\s*\u03bcs|\s*m?s|\s*seconds?)?|zero)\s+(?:to|until)\s+(?:t\s*=\s*)?(?=\d)",
    re.I,
)


# What the law allows beside its resistor: the capacitor, and the supply and switch that
# start it. Any other part is ``names_another_part``'s to find.
_PARTS = re.compile(r"\b(?:capacit(?:ors?|ances?)|switch|e\.?m\.?f)\b", re.I)


def _known_origin(stated: Stated, discharge: bool) -> bool:
    """A supply or starting potential sets the scale. A target voltage cannot."""
    voltage = next(g for g in stated.left if g.dimension == dimension_of("V"))
    before = stated.text[: voltage.start].lower()
    after = stated.text[stated.after_at(voltage) :].lower()
    if discharge:
        return bool(
            re.search(
                r"\b(?:(?:initially|starts?|starting|begins?) at|charged to|from"
                r"|initial voltage (?:of|is|=))\s*$",
                before,
            )
        )
    return bool(
        re.match(r"\s*(?:dc\s+)?(?:supply|battery|source)\b", after)
        or re.search(r"\b(?:supply|battery|source)(?: voltage)?\s*(?:of|is|=)?\s*$", before)
    )


def capacitor_path(question: str) -> GraphBlockSpec | None:
    """One initial condition and one end time. Do not invent a time window."""
    if not _AXES.search(question) or _OTHER_PART.search(question):
        return None
    if not re.search(r"\bcapacitor\b", question, re.I):
        return None
    stated = Stated.of(_FROM_ZERO.sub("for ", question))
    text = stated.text.lower()
    # An LED or a lamp in the loop bends the curve the law gives.
    if names_another_part(_PARTS.sub("", stated.text)):
        return None
    if _COMPLEX.search(text) or conditional_setup(text) or unread_in_request(text):
        return None
    discharge = bool(re.search(r"\bdischarg\w*\b", text))
    # A charging process by itself does not specify V(0). The charging
    # expression in the catalog starts from zero, even for a short interval.
    empty = starts_empty(text) is True
    if discharge == empty:
        return None
    if discharge and re.search(r"\b(?:charges|charging|battery|supply|source)\b", text):
        return None
    values = {g.dimension: g for g in stated.left}
    if len(values) != 4 or len(stated.left) != 4:
        return None
    params: dict[str, float] = {}
    for name, unit in (("R", "Ω"), ("capacitance", "F"), ("t", "s"), ("v_supply", "V")):
        g = values.get(dimension_of(unit))
        if not g or not g.si or not math.isfinite(g.si) or g.si <= 0:
            return None
        params[name] = g.si
    if not _known_origin(stated, discharge):
        return None
    duration = values[dimension_of("s")]
    if not re.search(r"\b(?:at|by|for|after|over|until|t\s*=)\s*$", text[: duration.start]):
        return None
    # Keep at least several samples per time constant in the steepest region.
    tau = params["R"] * params["capacitance"]
    if not tau or not 1e-6 <= params["t"] / tau <= 20:
        return None
    law = formula_spec("capacitor_discharge_voltage" if discharge else "capacitor_charging_voltage")
    if not law or not (expression := law.expression):
        return None
    x = axis("t", duration, "s")
    y = axis("V", values[dimension_of("V")], "V")

    def voltage(at: float) -> float:
        return evaluate(expression, {**params, "t": at})

    try:
        graph = relation_plot(Curve(voltage, 0, params["t"], x, y, samples=120))
    except (ValueError, ArithmeticError):
        return None
    if graph.points[0][1] == graph.points[-1][1] or graph.points[1][0] <= 0:
        return None
    return graph
