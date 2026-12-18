"""A graph of one school law between two quantities, drawn by the server from the question's
own values.

"Draw the current-voltage graph for a 5 ohm resistor from 0 to 10 V", "Can you also draw the
decay graph?" beside an 80 g sample with a 5-day half-life, and "sketch the P-V graph" of a
gas compressed at constant temperature each got "I couldn't draw this graph." (STEM round,
2026-12-06): the figure read had no block for a law's curve, only for a motion against time.
The read names the law and the question's values, never a point:

    {"kind": "relation", "law": "ohm", "values": {"resistance": "5 Ω"}, "x": "voltage",
     "from": "0 V", "to": "10 V"}

Every value must be one the question states, of its part's kind; the words must name the
law's setting (a resistor, not a lamp or a diode; a half-life; a constant temperature); and
the server works every point out from its own law: I = V/R, m = m₀(½)^(t/T), P = P₁V₁/V. A
block that does not hold draws nothing.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.graph_labels import axis_label
from app.modules.physics.scene_drawing.relation_laws import LAWS, X_KIND, Curve, Span, si
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.services.law_binding.givens import Given

logger = logging.getLogger(__name__)

Law = Literal["ohm", "boyle", "decay"]
_SAMPLES = 48
_AGAINST = chr(0x2013)  # the en dash of "I-V"
_MAX_TEXTS = 4
# "0", "0 V", "0.0 s": the origin, where an axis starts unless the question says otherwise.
_ZERO = re.compile(r"0+(?:\.0+)?(?:\s*[^\d\s.]\S*)?")


class _Relation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["relation"]
    law: Law
    values: dict[str, str] = Field(default_factory=dict, max_length=4)
    x: str | None = Field(default=None, max_length=20)
    start: str | None = Field(default=None, alias="from", max_length=30)
    end: str | None = Field(default=None, alias="to", max_length=30)


# What the words must name for each law: the setting the law holds in. A lamp's filament,
# a diode or a thermistor is no ohmic resistor; a gas law at any other condition is no
# Boyle's law; a decay names its half-life.
_SETTING: dict[Law, re.Pattern[str]] = {
    "ohm": re.compile(r"\bresist(?:or|ors|ance)\b|\bohmic\b", re.IGNORECASE),
    "boyle": re.compile(
        r"\b(?:constant|same|fixed|unchanged)\s+temperature\b|\bisothermal(?:ly)?\b|\bboyle",
        re.IGNORECASE,
    ),
    "decay": re.compile(r"\bhalf[\s-]?li(?:fe|ves)\b", re.IGNORECASE),
}
# A cell's own line falls (V = E - Ir): its internal resistance, emf or terminal voltage is
# no resistor's I-V line (review of #2898).
_NOT_OHMIC = re.compile(
    r"\b(?:lamps?|bulbs?|filaments?|diodes?|LEDs?|thermistors?|LDRs?)\b"
    r"|\binternal\s+resistance|\be\.?m\.?f\b|\bterminal\s+(?:voltage|p\.?d\b|potential)"
    r"|\bnon[\s-]?(?:ohmic|linear)\b|\bsemi-?conductors?\b",
    re.IGNORECASE,
)
# Each law's parts: the kinds its value may be (sample units), and whether the curve needs it.
# A decaying amount is a mass or an activity.
_PARTS: dict[Law, dict[str, tuple[tuple[str, ...], bool]]] = {
    "ohm": {"resistance": (("ohm",), True)},
    "boyle": {
        "pressure": (("Pa",), True),
        "volume": (("m^3",), True),
        "pressure2": (("Pa",), False),
        "volume2": (("m^3",), False),
    },
    "decay": {
        "amount": (("kg", "Bq"), True),
        "half_life": (("s",), True),
        "time": (("s",), False),
    },
}
_X_OF: dict[Law, tuple[str, ...]] = {
    "ohm": ("voltage", "current"),
    "boyle": ("volume",),
    "decay": ("time",),
}


def described_relation(body: str, texts: Sequence[str]) -> list[GraphBlockSpec]:
    """The graph one ```draw block describes, of the first of ``texts`` it checks against."""
    try:
        data = json.loads(body)
    except ValueError:
        return []
    if not isinstance(data, dict) or data.get("kind") != "relation":
        return []
    try:
        relation = _Relation.model_validate(data)
    except ValidationError as exc:
        logger.info("described relation not read: %s", exc.errors()[0].get("loc"))
        return []
    for text in [t for t in texts if t and t.strip()][:_MAX_TEXTS]:
        curve = _checked(relation, text)
        if curve is not None:
            return [_graph(relation.law, curve)]
    logger.info("described relation %s not drawn: no text it checks against", relation.law)
    return []


def _checked(relation: _Relation, text: str) -> Curve | None:
    """The law's curve when every value is one ``text`` states, of its part's kind, and the
    words name the law's setting; None otherwise."""
    law = relation.law
    if _SETTING[law].search(text) is None or (law == "ohm" and _NOT_OHMIC.search(text)):
        return None
    parts = _PARTS[law]
    if set(relation.values) - set(parts):
        return None
    if any(needed and name not in relation.values for name, (_, needed) in parts.items()):
        return None
    stated = Stated.of(text)
    held: dict[str, Given] = {}
    for name, written in relation.values.items():
        given = _take(stated, written, parts[name][0])
        if given is None or si(given) <= 0:
            return None
        held[name] = given
    x = _along(relation, law)
    if x is None:
        return None
    span = _span(relation, stated, X_KIND[x])
    if span is False or _leaves_out(stated, law):
        return None
    return LAWS[law](held, x, span, stated)


def _leaves_out(stated: Stated, law: Law) -> bool:
    """A stated value of a kind the law's parts take that the block left out: a second
    state at 300 kPa beside 2 L at 100 kPa, an 80 g the curve does not start from. Such a
    value is a point the curve would contradict (review of #2898). A value the question
    asks about is a point on the curve ("after 20 days?", "how long until only 5 g is
    left?"), and one a part took, said again, is that part ("draw the decay curve for that
    80 g sample", physics round, 2026-12-17, T16 #8): neither is such a point."""
    kinds = {dimension_of(sample) for samples, _ in _PARTS[law].values() for sample in samples}
    kinds.discard(None)
    own = [
        given
        for given in stated.left
        if given.dimension in kinds and not stated.asks(given) and not _said_again(given, stated)
    ]
    return Stated(stated.text, own, stated.taken).leaves_out(())


# Words that point back to a value said before: "that 80 g sample", "the same 80 g". A value
# equal to another with none ("2 L at 100 kPa to 1 L at 100 kPa") is a second measurement,
# a point the curve must hold (review of #3120).
_BACK = re.compile(r"\b(?:that|this|the|same|those|these)\s+$", re.IGNORECASE)


def _said_again(given: Given, stated: Stated) -> bool:
    if _BACK.search(stated.text[max(0, given.start - 12) : given.start]) is None:
        return False
    return any(
        used.dimension == given.dimension and math.isclose(si(used), si(given), rel_tol=1e-9)
        for used in stated.taken
    )


def _along(relation: _Relation, law: Law) -> str | None:
    """The quantity along the x axis: the one the axis's stated ends are of, else the one
    the block names, else the law's own. "Draw the current-voltage graph ... from 0 to 10 V"
    was read with "x": "current" and its ends in volts: the ends are the voltage's."""
    named = relation.x or _X_OF[law][0]
    ends = [end for end in (relation.start, relation.end) if end and not _ZERO.fullmatch(end)]
    for end in ends:
        kinds = [x for x in _X_OF[law] if _of_kind(end, X_KIND[x])]
        if len(kinds) == 1:
            return kinds[0]
    return named if named in _X_OF[law] else None


def _of_kind(written: str, samples: tuple[str, ...]) -> bool:
    """``written`` is one quantity of one of ``samples``' kinds ("10 V" of "V")."""
    read = Stated.of(written).left
    kinds = {dimension_of(sample) for sample in samples}
    return len(read) == 1 and read[0].dimension is not None and read[0].dimension in kinds


def _span(relation: _Relation, stated: Stated, samples: tuple[str, ...]) -> Span | Literal[False]:
    """The x axis's stated ends, each one the question states; False when one is not. An
    axis that starts at 0 needs no statement: "from 0 to 10 V" was read "from": "0"."""
    ends: list[Given | None] = []
    for at, written in enumerate((relation.start, relation.end)):
        if written is None or (at == 0 and _ZERO.fullmatch(written.strip())):
            ends.append(None)
            continue
        given = _take(stated, written, samples)
        if given is None:
            return False
        ends.append(given)
    low, high = ends
    if low is not None and high is not None and si(high) <= si(low):
        return False
    return low, high


def _take(stated: Stated, written: str, samples: tuple[str, ...]) -> Given | None:
    """The stated quantity ``written`` names, of one of ``samples``' kinds. A value said once
    may stand for two parts (an end of the axis that is also a state: "compressed to
    0.5 L", drawn down to 0.5 L)."""
    for pool in (stated.left, stated.taken):
        for sample in samples:
            found = Stated(stated.text, list(pool)).equal_to(written, sample)
            if found:
                given = found[0]
                if given in stated.left:
                    stated.left.remove(given)
                    stated.taken.append(given)
                return given
    return None


def _graph(law: Law, curve: Curve) -> GraphBlockSpec:
    step = (curve.high - curve.low) / _SAMPLES
    points = []
    for i in range(_SAMPLES + 1):
        at = curve.low + step * i
        points.append([round(at / curve.x.scale, 6), round(curve.y_of(at) / curve.y.scale, 6)])
    x, y = curve.x, curve.y
    return GraphBlockSpec(
        type="trajectory",
        expr=f"{y.symbol}({x.symbol})",
        variable=x.symbol,
        x_min=points[0][0],
        x_max=points[-1][0],
        points=points,
        title=f"{y.symbol}{_AGAINST}{x.symbol}",
        x_label=axis_label(x.symbol, x.unit),
        y_label=axis_label(y.symbol, y.unit) if y.unit else y.symbol,
    )
