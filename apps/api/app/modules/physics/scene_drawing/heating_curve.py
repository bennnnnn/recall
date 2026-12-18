"""A heating or cooling curve: the temperature against the heat supplied, from the question's
own values.

"100 g of ice at -10 °C is heated to water at 20 °C … draw the heating curve" got "I couldn't
draw this graph." (physics round, 2026-12-17, T13 #11): a relation graph had no law for it.
The curve is the textbook one: a straight rise through each phase, Q = mcΔT, and a flat step
at each change of phase the temperatures pass through, Q = mL. The server works out every
corner; a phase the curve crosses whose specific heat the question does not state, or a change
of phase it passes without its latent heat, draws nothing, and so does a stated constant the
curve would leave out.
"""

from __future__ import annotations

import re
from itertools import pairwise

from app.modules.physics.scene_drawing.relation_laws import Axis, Curve, Span, si
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.services.law_binding.givens import Given
from app.services.units import CELSIUS_OFFSET_K

# Water's own changes of phase, which a question about ice, water or steam need not state.
_WATER = re.compile(r"\b(?:ice|water|steam)\b", re.IGNORECASE)
_WATER_MELTS = CELSIUS_OFFSET_K
_WATER_BOILS = CELSIUS_OFFSET_K + 100.0
# The phases in order and the change between each two: the part holding its temperature and
# the part holding its latent heat.
_PHASES = ("c_solid", "c_liquid", "c_gas")
_CHANGES = (("melting", "fusion", _WATER_MELTS), ("boiling", "vaporization", _WATER_BOILS))


def heating(held: dict[str, Given], x: str, span: Span, stated: Stated) -> Curve | None:
    """T against Q (or against t at a stated power), heating or cooling, from ``start`` to
    ``end``, a flat step alone when they are one change of phase's temperature (ice at 0 °C
    melted to water at 0 °C); None when a phase on the way has no stated specific heat or a
    change of phase no stated latent heat, or a stated constant has no place on it."""
    if span != (None, None) or (x == "time" and "power" not in held):
        return None
    mass, first, last = si(held["mass"]), si(held["start"]), si(held["end"])
    temperature = _temperature_axis(held["start"])
    changes = _changes(held, stated.text)
    if mass <= 0 or temperature is None or changes is None:
        return None
    walk = _walk(held, mass, first, last, changes)
    if walk is None:
        return None
    corners, used = walk
    if corners[-1][0] <= 0:
        return None  # no heat on the way: one temperature with no change of phase at it
    if set(held) - _SETTING_PARTS - used:
        return None  # a stated specific or latent heat the curve has no place for
    if x == "time":
        power = si(held["power"])
        if power <= 0:
            return None
        corners = [(heat / power, at) for heat, at in corners]
    return _curve(corners, x, temperature)


# The parts that set the curve rather than lie on it.
_SETTING_PARTS = frozenset({"mass", "start", "end", "power", "melting", "boiling"})


def _changes(held: dict[str, Given], text: str) -> list[tuple[float, str]] | None:
    """Each change of phase at a known temperature, lowest first: (kelvin, the part that holds
    its latent heat). A latent heat with no temperature for it, stated or water's own, is a
    value the curve cannot place: None."""
    out: list[tuple[float, str]] = []
    for place, latent, water in _CHANGES:
        at = si(held[place]) if place in held else water if _WATER.search(text) else None
        if at is None:
            if latent in held:
                return None
            continue
        out.append((at, latent))
    temperatures = [at for at, _ in out]
    return out if temperatures == sorted(temperatures) else None


def waters_own(values: dict[str, str], text: str) -> dict[str, str]:
    """The block's melting and boiling points, held to what a question about water states.
    Water's own point the question never states goes: the read wrote "melting": "0 C" for
    ice the question never gave a melting point for, which no stated value would take. One
    the question states ("ice melts at 0 °C") is kept, and added when the block left it out,
    so the curve takes it rather than leaving a stated temperature it would contradict
    (review of #3123)."""
    if _WATER.search(text) is None:
        return values
    out = dict(values)
    stated = Stated.of(text).left
    for place, _, water in _CHANGES:
        said = next((given for given in stated if _is_kelvin(given, water)), None)
        read = Stated.of(f"at {out.get(place, '')}").left if place in out else []
        if said is not None and place not in out:
            out[place] = f"{said.value:g} {said.unit}"
        elif said is None and len(read) == 1 and _is_kelvin(read[0], water):
            del out[place]
    return out


def _is_kelvin(given: Given, kelvin: float) -> bool:
    return (
        given.si is not None
        and given.dimension == dimension_of("K")
        and abs(given.si - kelvin) < 0.01
    )


def _walk(
    held: dict[str, Given],
    mass: float,
    first: float,
    last: float,
    changes: list[tuple[float, str]],
) -> tuple[list[tuple[float, float]], set[str]] | None:
    """The curve's corners, (heat so far in J, kelvin), from ``first`` to ``last``, and the
    parts it used. A change of phase strictly between them needs its latent heat; one at either
    end is a flat step only when its latent heat is stated ("ice at 0 °C" melted first)."""
    low, high = sorted((first, last))
    flats = [(at, latent) for at, latent in changes if low <= at <= high]
    if any(latent not in held and low < at < high for at, latent in flats):
        return None
    flats = [(at, latent) for at, latent in flats if latent in held]
    flats.sort(reverse=last < first)
    corners = [(0.0, first)]
    used: set[str] = set()
    for at, latent in [*flats, (last, None)]:
        heat, now = corners[-1]
        if at != now:
            phase = _phase((at + now) / 2, changes, held)
            if phase is None:
                return None
            used.add(phase)
            corners.append((heat + mass * si(held[phase]) * abs(at - now), at))
        if latent is not None:
            used.add(latent)
            corners.append((corners[-1][0] + mass * si(held[latent]), at))
    return corners, used


def _phase(at: float, changes: list[tuple[float, str]], held: dict[str, Given]) -> str | None:
    """The specific heat of the phase at ``at`` kelvin, when stated: solid below the melting
    point, liquid to the boiling point, gas above it. With no change of phase known, the one
    specific heat the question states."""
    if not changes:
        stated = [phase for phase in _PHASES if phase in held]
        return stated[0] if len(stated) == 1 else None
    known = [latent for _, latent in changes]
    base = 0 if "fusion" in known else 1
    phase = _PHASES[base + sum(1 for point, _ in changes if point < at)]
    return phase if phase in held else None


def _temperature_axis(start: Given) -> Axis | None:
    """The temperature axis in the question's own scale: °C or K."""
    unit = start.unit.replace(" ", "")
    if unit in {"K", "kelvin", "kelvins"}:
        return Axis("T", "K", 1.0)
    if unit.endswith("C") or "celsius" in unit.lower():
        return Axis("T", "°C", 1.0, CELSIUS_OFFSET_K)
    return None


def _curve(corners: list[tuple[float, float]], x: str, temperature: Axis) -> Curve:
    """The piecewise straight curve through ``corners``, its x axis in a unit its span reads in."""
    top = corners[-1][0]
    if x == "time":
        along = Axis("t", "min", 60.0) if top >= 600 else Axis("t", "s", 1.0)
    else:
        along = next(
            (
                Axis("Q", unit, scale)
                for unit, scale in (("MJ", 1e6), ("kJ", 1e3))
                if top >= 10 * scale
            ),
            Axis("Q", "J", 1.0),
        )

    def temperature_at(heat: float) -> float:
        for (h0, t0), (h1, t1) in pairwise(corners):
            if heat <= h1:
                return t0 if h1 == h0 else t0 + (t1 - t0) * (heat - h0) / (h1 - h0)
        return corners[-1][1]

    return Curve(temperature_at, 0.0, top, along, temperature, corners=tuple(h for h, _ in corners))
