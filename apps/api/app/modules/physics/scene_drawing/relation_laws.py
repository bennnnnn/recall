"""The curves of the school laws a relation graph draws, each from the question's values.

``relation_graph`` checks a described block against the question; these work its points out
from the law itself: I = V/R, P = P₁V₁/V, m = m₀(½)^(t/T). Each takes the held values (SI
by ``si``), the quantity along x and the axis's stated ends, and gives the curve in SI with
its two axes in the question's own units, or None when the values make no curve.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.services.law_binding.givens import Given


@dataclass(frozen=True)
class Axis:
    """One quantity on an axis: its symbol, the unit it is drawn in, that unit's size in SI and
    its zero in SI (°C: 273.15 K)."""

    symbol: str
    unit: str
    scale: float
    offset: float = 0.0


@dataclass(frozen=True)
class Curve:
    """The law's curve: y of x, both in SI, over [low, high] in SI, and the two axes; the x of
    each corner a piecewise curve turns at, drawn as a point of its own, and how many points a
    curve that turns often needs."""

    y_of: Callable[[float], float]
    low: float
    high: float
    x: Axis
    y: Axis
    corners: tuple[float, ...] = ()
    samples: int = 48


# The quantity along the x axis each law draws against, and its kind; ohm's either way.
X_KIND: dict[str, tuple[str, ...]] = {
    "voltage": ("V",),
    "current": ("A",),
    "volume": ("m^3",),
    "time": ("s",),
    "heat": ("J",),
}
Span = tuple[Given | None, Given | None]


def si(given: Given) -> float:
    """``given`` in SI, or as written when it has no unit."""
    return given.si if given.si is not None else given.value


def axis(symbol: str, given: Given | None, si_unit: str) -> Axis:
    """An axis in the question's own unit for it, else in SI."""
    if given is not None and given.si is not None and given.value and given.unit:
        return Axis(symbol, given.unit, given.si / given.value)
    return Axis(symbol, si_unit, 1.0)


def _largest(stated: Stated, samples: tuple[str, ...]) -> Given | None:
    kind = dimension_of(samples[0])
    values = [g for g in [*stated.taken, *stated.left] if g.dimension == kind and si(g) > 0]
    return max(values, key=si, default=None)


def _current_axis(largest: float) -> Axis:
    """A current axis in A, or in mA or µA when the line's largest current is small (a
    1 MΩ resistor at 10 V carries 10 µA, drawn in A as a staircase of rounded points)."""
    if largest < 1e-4:
        return Axis("I", "µA", 1e-6)
    if largest < 0.1:
        return Axis("I", "mA", 1e-3)
    return Axis("I", "A", 1.0)


def ohm(held: dict[str, Given], x: str, span: Span, stated: Stated) -> Curve | None:
    """I = V/R, a straight line through the origin; voltage along x, or current."""
    resistance = si(held["resistance"])
    low, high = span
    top = high or _largest(stated, X_KIND[x])
    if top is None:
        return None
    volts = axis("V", top if x == "voltage" else None, "V")
    amps = axis("I", top, "A") if x == "current" else _current_axis(si(top) / resistance)
    start = si(low) if low is not None else 0.0
    if si(top) <= start:
        return None
    if x == "voltage":
        return Curve(lambda v: v / resistance, start, si(top), volts, amps)
    return Curve(lambda i: i * resistance, start, si(top), amps, volts)


def boyle(held: dict[str, Given], x: str, span: Span, stated: Stated) -> Curve | None:
    """P = P₁V₁/V at one temperature, between the volumes the question states (or about
    the one it states). A second state that does not keep PV is another gas: no graph."""
    p1, v1 = si(held["pressure"]), si(held["volume"])
    product = p1 * v1
    p2, v2 = held.get("pressure2"), held.get("volume2")
    if p2 is not None and v2 is not None:
        if not math.isclose(si(p2) * si(v2), product, rel_tol=1e-3):
            return None
    volumes = [v1] + ([si(v2)] if v2 is not None else [])
    if v2 is None and p2 is not None:
        volumes.append(product / si(p2))  # the asked state's volume, on the axis too
    low, high = span
    start = si(low) if low is not None else min(volumes) / 2
    stop = si(high) if high is not None else max(volumes) * 1.25
    if start <= 0 or stop <= start:
        return None
    pressure = axis("P", held["pressure"], "Pa")
    volume = axis("V", held["volume"], "m³")
    return Curve(lambda v: product / v, start, stop, volume, pressure)


def decay(held: dict[str, Given], x: str, span: Span, stated: Stated) -> Curve | None:
    """m = m₀(½)^(t/T), a mass or an activity, from t = 0: to the time the question states,
    else four half-lives."""
    amount, half = held["amount"], si(held["half_life"])
    low, high = span
    ends = high or held.get("time")
    stop = si(ends) if ends is not None else 4 * half
    start = si(low) if low is not None else 0.0
    if stop <= start:
        return None
    n0 = si(amount)
    time = axis("t", held["half_life"] if ends is None else ends, "s")
    kind = amount.dimension
    symbol = "m" if kind == dimension_of("kg") else "A"
    quantity = axis(symbol, amount, amount.unit or "")
    return Curve(lambda t: n0 * 0.5 ** (t / half), start, stop, time, quantity)


# Where an oscillation starts: at an end of its swing when it is released from there ("pulled
# down and released", "displaced 5 cm and let go"), else at its middle, the textbook's
# x = A sin ωt.
_FROM_AN_END = re.compile(
    r"\b(?:releas(?:e|ed|ing)|let\s+go|pulled|displaced|stretched|compressed)\b"
    r"|\bstarts?\s+(?:at|from)\s+(?:the\s+|its\s+)?(?:maximum|max|amplitude|extreme|end)",
    re.IGNORECASE,
)
# The quantity of an oscillation a graph shows, by the block's "y".
SHM_Y = ("displacement", "velocity", "acceleration")
_PERIODS = 2


def shm(
    held: dict[str, Given], x: str, span: Span, stated: Stated, y: str = "displacement"
) -> Curve | None:
    """x = A sin ωt (or A cos ωt, released from an end), or its velocity or acceleration, over
    two periods or the time the question states. A frequency and a period that disagree are
    two oscillations: no graph."""
    amplitude = si(held["amplitude"])
    cycle = _cycle(held.get("frequency"), held.get("period"))
    low, high = span
    ends = high or held.get("time")
    if cycle is None or y not in SHM_Y:
        return None
    start = si(low) if low is not None else 0.0
    stop = si(ends) if ends is not None else _PERIODS * cycle
    if stop <= start or (stop - start) / cycle > _MOST_PERIODS:
        return None
    omega = 2 * math.pi / cycle
    phase = math.pi / 2 if _FROM_AN_END.search(stated.text) else 0.0
    shown = held.get("period") or ends
    time = axis("t", shown, "s") if shown is not None else Axis("t", "s", 1.0)
    if cycle < 0.1 and time.unit == "s":
        time = Axis("t", "ms", 1e-3)
    length = axis("x", held["amplitude"], "m")
    samples = _SAMPLES_PER_PERIOD * math.ceil((stop - start) / cycle)
    if y == "velocity":
        speed = Axis("v", f"{length.unit}/s", length.scale)
        return Curve(
            lambda t: amplitude * omega * math.cos(omega * t + phase),
            start,
            stop,
            time,
            speed,
            samples=samples,
        )
    if y == "acceleration":
        rate = Axis("a", f"{length.unit}/s²", length.scale)
        return Curve(
            lambda t: -amplitude * omega**2 * math.sin(omega * t + phase),
            start,
            stop,
            time,
            rate,
            samples=samples,
        )
    return Curve(
        lambda t: amplitude * math.sin(omega * t + phase),
        start,
        stop,
        time,
        length,
        samples=samples,
    )


_MOST_PERIODS = 10
_SAMPLES_PER_PERIOD = 32


def _cycle(frequency: Given | None, period: Given | None) -> float | None:
    """The period in s, from the stated period or frequency; None with neither, or when the
    two disagree."""
    if period is not None and frequency is not None:
        if not math.isclose(si(frequency) * si(period), 1.0, rel_tol=1e-3):
            return None
    if period is not None:
        return si(period)
    return 1 / si(frequency) if frequency is not None else None
