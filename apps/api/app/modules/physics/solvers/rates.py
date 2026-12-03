"""Distance, speed and time: d = vt and average speed, in the question's units or in SI.

"150 km in 2 h" is 75 km/h, worked in the question's own units. "5000 m in 14.5 minutes, in
m/s" was worked as 5000 m over 14.5 min = 345 m/min and only then turned into 5.75 m/s
(live, 2026-11-06): a question that asks for an SI unit, or whose givens mix SI and other
units, is worked in SI, each given converted first (14.5 min times 60 = 870 s on its Given line,
``direct._given_value``), as every catalog law is.
"""

from __future__ import annotations

import math

from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solvers.results import PhysicsResult, QuantityResult
from app.services.solving import SolveServiceError
from app.services.stem.times_sign import times

_RATE_OPERATIONS = {"average_speed", "rate_speed", "rate_distance", "rate_time"}


def _same_unit(left: str, right: str) -> bool:
    """One unit however it is spelled: "hours" is the "h" of "km/h"."""
    from app.modules.physics.givens import unit_expression

    return (unit_expression(left) or left) == (unit_expression(right) or right)


def _rate_parts(speed_unit: str) -> tuple[str, str] | None:
    """A speed unit's length and its time, each a spelling the unit table reads.

    "km/h" is km over h as written. A speed written with no slash is read from the table:
    "miles per hour" and "mph" are mi over h. Split as text, they had no slash, and the
    train at 60 miles per hour for 4.5 hours was left to the model (2026-11-11).
    """
    if "/" in speed_unit:
        length, time = speed_unit.split("/", 1)
        return length, time
    from app.modules.physics.givens import unit_expression

    expression = unit_expression(speed_unit)
    parts = expression.split(" / ") if expression else []
    if len(parts) != 2:
        return None
    above, below = (_short_spelling(part.strip()) for part in parts)
    return None if above is None or below is None else (above, below)


def _short_spelling(expression: str) -> str | None:
    """The shortest spelling the unit table reads as this Pint unit: "mile" is "mi"."""
    from app.modules.physics.givens import PHYSICS_UNITS

    spellings = [
        spelling
        for table in (PHYSICS_UNITS.symbols, PHYSICS_UNITS.words)
        for spelling, read in table.items()
        if read == expression
    ]
    return min(spellings, key=len) if spellings else None


def _in_si(value: float, unit: str, si: str) -> tuple[float, str]:
    """The value in the SI unit ``si``; a unit Pint cannot read is refused."""
    from app.modules.physics.givens import unit_expression
    from app.services.stem.units import get_unit_registry

    ureg = get_unit_registry()
    try:
        quantity = ureg.Quantity(value, unit_expression(unit) or unit)
        return float(quantity.to(ureg(unit_expression(si) or si)).magnitude), si
    except Exception as exc:
        raise SolveServiceError(f"cannot convert {unit} to {si}") from exc


def _rate_number(value: float) -> str:
    """Format a checked scalar without inventing presentation precision."""
    if not math.isfinite(value):
        raise SolveServiceError("rate result must be finite")
    return f"{value:.12g}"


def _rate_substitution(
    symbol: str, left: tuple[float, str], right: tuple[float, str], *, divide: bool
) -> str:
    """The plugged-in rate row, with the numbers the rate was worked from: the question's
    units when they agree, the SI ones it was converted to when they do not. The givens'
    conversions are shown from this row, so "5 km" at "25 m/s" reads 5 km = 5000 m first,
    then 5000 m over 25 m/s, never 5 km over 25 m/s (2026-11-01)."""
    from app.modules.physics.display import latex_given, latex_unit

    first = f"{latex_given(left[0])}{latex_unit(left[1])}"
    second = f"{latex_given(right[0])}{latex_unit(right[1])}"
    if divide:
        return rf"{symbol} = \frac{{{first}}}{{{second}}}"
    return f"{symbol} = {times(first, second)}"


def _result(
    formula: str, working: str, value: float, unit: str, substitution: str
) -> PhysicsResult:
    return PhysicsResult(
        answer=working,
        formulas=(formula,),
        quantities=(QuantityResult("", value, unit),),
        substitutions=(substitution,),
    )


def _speed(params: dict[str, float], units: dict[str, str]) -> PhysicsResult:
    """v = d/t in the question's own units: "km" over "hours" is km/h."""
    from app.modules.physics.display import plain_unit

    distance, duration = params.get("d"), params.get("t")
    distance_unit, time_unit = units.get("d"), units.get("t")
    if (
        distance is None
        or duration is None
        or distance_unit is None
        or time_unit is None
        or distance < 0
        or duration <= 0
    ):
        raise SolveServiceError("speed requires a non-negative distance and positive time")
    value = distance / duration
    answer_unit = f"{plain_unit(distance_unit)}/{plain_unit(time_unit)}"
    working = (
        rf"v = \frac{{d}}{{t}} = "
        rf"\frac{{{_rate_number(distance)}\,\mathrm{{{distance_unit}}}}}"
        rf"{{{_rate_number(duration)}\,\mathrm{{{time_unit}}}}} = "
        rf"{_rate_number(value)}\,\mathrm{{{answer_unit}}}"
    )
    substitution = _rate_substitution(
        "v", (distance, distance_unit), (duration, time_unit), divide=True
    )
    return _result(r"v = \frac{d}{t}", working, value, answer_unit, substitution)


def _distance(params: dict[str, float], units: dict[str, str]) -> PhysicsResult:
    """d = vt; a speed and a time on two clocks (54 km/h for 10 s) are worked in m/s and s."""
    speed, duration = params.get("v"), params.get("t")
    speed_unit, time_unit = units.get("v"), units.get("t")
    parts = _rate_parts(speed_unit) if speed_unit else None
    if (
        speed is None
        or duration is None
        or speed_unit is None
        or time_unit is None
        or speed < 0
        or duration < 0
        or parts is None
    ):
        raise SolveServiceError("distance requires a non-negative speed and time")
    distance_unit, speed_time_unit = parts
    if not _same_unit(speed_time_unit, time_unit):
        speed, speed_unit = _in_si(speed, speed_unit, "m/s")
        duration, time_unit = _in_si(duration, time_unit, "s")
        distance_unit = "m"
    value = speed * duration
    working = (
        rf"d = vt = "
        rf"{_rate_number(speed)}\,\mathrm{{{speed_unit}}} \times "
        rf"{_rate_number(duration)}\,\mathrm{{{time_unit}}} = "
        rf"{_rate_number(value)}\,\mathrm{{{distance_unit}}}"
    )
    substitution = _rate_substitution("d", (speed, speed_unit), (duration, time_unit), divide=False)
    return _result(r"d = vt", working, value, distance_unit, substitution)


def _time(params: dict[str, float], units: dict[str, str]) -> PhysicsResult:
    """t = d/v; a distance and a speed on two rulers (3 km at 2 m/s) are worked in m and m/s."""
    distance, speed = params.get("d"), params.get("v")
    distance_unit, speed_unit = units.get("d"), units.get("v")
    parts = _rate_parts(speed_unit) if speed_unit else None
    if (
        distance is None
        or speed is None
        or distance_unit is None
        or speed_unit is None
        or distance < 0
        or speed <= 0
        or parts is None
    ):
        raise SolveServiceError("time requires a non-negative distance and positive speed")
    speed_distance_unit, answer_unit = parts
    if not _same_unit(speed_distance_unit, distance_unit):
        distance, distance_unit = _in_si(distance, distance_unit, "m")
        speed, speed_unit = _in_si(speed, speed_unit, "m/s")
        answer_unit = "s"
    value = distance / speed
    working = (
        rf"t = \frac{{d}}{{v}} = "
        rf"\frac{{{_rate_number(distance)}\,\mathrm{{{distance_unit}}}}}"
        rf"{{{_rate_number(speed)}\,\mathrm{{{speed_unit}}}}} = "
        rf"{_rate_number(value)}\,\mathrm{{{answer_unit}}}"
    )
    substitution = _rate_substitution(
        "t", (distance, distance_unit), (speed, speed_unit), divide=True
    )
    return _result(r"t = \frac{d}{v}", working, value, answer_unit, substitution)


# Each rate quantity's SI unit, and the one an operation answers in.
_SI = {"d": "m", "t": "s", "v": "m/s"}
_ANSWERS = {"average_speed": "v", "rate_speed": "v", "rate_distance": "d", "rate_time": "t"}


def _in_si_when_asked(
    intent: PhysicsIntent, params: dict[str, float], units: dict[str, str]
) -> tuple[dict[str, float], dict[str, str]]:
    """The givens in SI when the question asks for its answer in SI ("in m/s") or writes
    them in SI and other units at once (5000 m in 14.5 minutes); else as written."""
    answer = _ANSWERS.get(intent.physics_op or "")
    asked = intent.asked_unit
    given = {name: unit for name, unit in units.items() if name in _SI and name in params}
    written_si = {name: _same_unit(unit, _SI[name]) for name, unit in given.items()}
    asks_si = bool(asked and answer and _same_unit(asked, _SI[answer]))
    mixed = len(set(written_si.values())) > 1
    if not (asks_si or mixed) or all(written_si.values()):
        return params, units
    converted = dict(params)
    si_units = dict(units)
    for name, unit in given.items():
        converted[name], si_units[name] = _in_si(params[name], unit, _SI[name])
    return converted, si_units


def _solve_distance_speed_time(intent: PhysicsIntent) -> PhysicsResult:
    """Solve one closed distance-speed-time request, in SI when the question asks for SI
    or mixes SI with other units, else in its supplied units."""
    params, units = _in_si_when_asked(
        intent, intent.physics_params or {}, intent.physics_units or {}
    )
    op = intent.physics_op
    if op in {"average_speed", "rate_speed"}:
        return _speed(params, units)
    if op == "rate_distance":
        return _distance(params, units)
    if op == "rate_time":
        return _time(params, units)
    raise SolveServiceError(f"unsupported rate operation: {op}")  # pragma: no cover
