"""Checks on a solved result against its question: the asked quantity and the asked unit."""

from __future__ import annotations

import math
import re
from dataclasses import replace

from app.modules.physics.ask import result_dimension, result_reading
from app.modules.physics.catalog import formula_spec
from app.modules.physics.display import plain_number
from app.modules.physics.givens import unit_dimension, unit_expression, unit_readings
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solver import PhysicsResult
from app.modules.physics.solvers.results import QuantityResult
from app.services.law_binding.inverse import stated_result
from app.services.law_binding.spec import FormulaSpec


def _finds_a_change(intent: PhysicsIntent, spec: FormulaSpec) -> bool:
    """The solve finds a change: the law's own result, or, on a law solved backwards from a
    stated result (``binding.bind_solved_for``), the input it was solved for."""
    given = intent.physics_params or {}
    result = stated_result(spec)
    if result is None or result.name not in given:
        return spec.result_symbol.startswith(r"\Delta")
    found = [v.symbol for v in spec.variables if v.visible and v.name not in given]
    return bool(found) and all(symbol.startswith(r"\Delta") for symbol in found)


def _in_the_asked_unit(intent: PhysicsIntent, result: PhysicsResult) -> PhysicsResult:
    """Each result of the asked unit's kind, shown in that unit ("in kWh")."""
    expression = _asked_expression(intent.asked_unit) if intent.asked_unit else None
    target = unit_dimension(expression) if expression else None
    if target is None or intent.asked_unit is None:
        return result
    # A rise of 10 K is a rise of 10 °C: a law for a change moves no zero, and the offset
    # made it -263.15 °C.
    spec = formula_spec(intent.physics_op) if intent.physics_op else None
    change = spec is not None and _finds_a_change(intent, spec)
    quantities: list[QuantityResult] = []
    # The unit each kept result was solved in, to tell a restatement from a twin.
    solved_in: list[str] = []
    for item in result.quantities:
        reading = result_reading(item.unit)
        if reading is None or reading[0] != target[0]:
            quantities.append(item)
            solved_in.append(item.unit)
            continue
        shift = 0.0 if change else reading[2] - target[2]
        # A note that only restated the value in this unit ("2.48 eV") is now the value.
        restated = item.detail is not None and re.fullmatch(
            rf"\s*-?[\d.]+(?:[eE][-+]?\d+)?\s*{re.escape(intent.asked_unit)}\s*", item.detail
        )
        shown = replace(
            item,
            value=(item.value * reading[1] + shift) / target[1],
            signed_value=(
                (item.signed_value * reading[1] + shift) / target[1]
                if item.signed_value is not None
                else None
            ),
            unit=intent.asked_unit,
            detail=None if restated else item.detail,
        )
        # One result given in two units ("J (eV)") is one result once both are
        # in eV. Two results that only share a value (45° components) stay two.
        if not any(
            unit != item.unit
            and other.symbol == shown.symbol
            and other.detail == shown.detail
            and other.unit == shown.unit
            and math.isclose(other.value, shown.value)
            for other, unit in zip(quantities, solved_in, strict=True)
        ):
            quantities.append(shown)
            solved_in.append(item.unit)
    return replace(result, quantities=tuple(quantities))


def _asked_expression(unit: str) -> str | None:
    """The Pint expression of an asked unit: the table's spelling, else its factors read one
    by one ("cm/s^2", which the table lists only as "cm/s" and "m/s^2", ``unit_runs``)."""
    readings = unit_readings(unit)
    return unit_expression(unit) or (readings[-1] if len(readings) > 1 else None)


# A gas stated in litres or atmospheres is a chemistry class's question, and its answer reads
# in those units too: 49.2 L, not 0.0492 m³. A gas stated in m³ or Pa keeps SI.
_CHEMISTRY_GAS = frozenset({"atm", "mmhg", "torr", "l", "ml", "liter", "liters", "litre", "litres"})
_SI_GAS = frozenset({"m^3", "m³", "pa", "kpa", "mpa", "cm^3", "cm³"})
_CHEMISTRY_RESULTS = {"m^3": "L", "m³": "L", "Pa": "atm"}


def _in_context_units(intent: PhysicsIntent, result: PhysicsResult) -> PhysicsResult:
    """A volume or pressure left in SI, shown in L or atm when the givens are chemistry's."""
    if intent.asked_unit is not None:
        return result
    result = _per_gram_of_givens(intent, _per_time_of_givens(intent, result))
    result = _readable_time(_kwh_of_givens(intent, _celsius_change_of_givens(intent, result)))
    written = {unit.lower() for unit in (intent.physics_units or {}).values()}
    if not written & _CHEMISTRY_GAS or written & _SI_GAS:
        return result
    for unit in {
        _CHEMISTRY_RESULTS[item.unit]
        for item in result.quantities
        if item.unit in _CHEMISTRY_RESULTS
    }:
        target = intent.model_copy(update={"asked_unit": unit})
        converted = _in_the_asked_unit(target, result)
        result = replace(
            result,
            quantities=tuple(
                new
                if old.unit in _CHEMISTRY_RESULTS and _CHEMISTRY_RESULTS[old.unit] == unit
                else old
                for old, new in zip(result.quantities, converted.quantities, strict=True)
            ),
        )
    return result


# A rate from a half-life in years is per year: 1.21e-4 1/yr, not 3.83e-12 1/s. The per-time
# unit a rate takes from the time its givens share, by Pint expression, so every
# spelling the unit table reads ("hrs", "hours", "h") gives one answer unit.
_SHORT_TIME = {"year": "yr", "day": "day", "hour": "h", "minute": "min"}
_TIME = "[time]^1"


_SPECIFIC_HEAT = "J/kg/K"
_PER_GRAM_SPECIFIC_HEAT = "J/(g·°C)"


def _per_gram_of_givens(intent: PhysicsIntent, result: PhysicsResult) -> PhysicsResult:
    """A specific heat in J/(g·°C) when every mass is in grams and a temperature in °C.

    That is how a chemistry class writes both the data and the answer: 0.558 J/(g·°C), not
    558 J/(kg·K).
    """
    if not any(item.unit == _SPECIFIC_HEAT for item in result.quantities):
        return result
    expressions = [unit_expression(unit) for unit in (intent.physics_units or {}).values()]
    masses = [
        expression
        for expression in expressions
        if (reading := unit_dimension(expression or "")) and reading[0] == "[mass]^1"
    ]
    if not masses or set(masses) != {"gram"} or "degC" not in expressions:
        return result
    target = intent.model_copy(update={"asked_unit": _PER_GRAM_SPECIFIC_HEAT})
    converted = _in_the_asked_unit(target, result)
    return replace(
        result,
        quantities=tuple(
            new if old.unit == _SPECIFIC_HEAT else old
            for old, new in zip(result.quantities, converted.quantities, strict=True)
        ),
    )


# A given's unit as the question wrote it, in Celsius: "°C", "J/kg °C", "degC".
_CELSIUS = re.compile(r"°\s*C\b|\bdeg\s*C\b|\u2103|celsius", re.IGNORECASE)


def _celsius_change_of_givens(intent: PhysicsIntent, result: PhysicsResult) -> PhysicsResult:
    """A temperature change in °C when the question writes its temperatures in °C: a rise
    of 2 K is a rise of 2 °C, and "by how much will the temperature rise? (c is 900 J/kg °C)"
    was answered "2 K" (G8 t33, 2026-11-18). Only a change: a temperature itself in kelvin
    is another number in Celsius, and stays as solved."""
    spec = formula_spec(intent.physics_op or "")
    if spec is None or not spec.result_symbol.startswith("\\Delta"):
        return result
    if not any(_CELSIUS.search(unit) for unit in (intent.physics_units or {}).values()):
        return result
    return replace(
        result,
        quantities=tuple(
            replace(item, unit="degC") if item.unit == "K" else item for item in result.quantities
        ),
    )


def _per_time_of_givens(intent: PhysicsIntent, result: PhysicsResult) -> PhysicsResult:
    """A per-second result, per the one time unit every time given shares."""
    if intent.asked_unit is not None:
        return result
    spellings = {
        unit
        for unit in (intent.physics_units or {}).values()
        if (reading := unit_dimension(unit_expression(unit) or "")) and reading[0] == _TIME
    }
    short = {_SHORT_TIME.get(unit_expression(unit) or "") for unit in spellings}
    if len(spellings) == 0 or len(short) != 1 or None in short:
        return result
    unit = short.pop()
    reading = unit_dimension(unit_expression(next(iter(spellings))) or "")
    if unit is None or reading is None:
        return result
    return replace(
        result,
        quantities=tuple(
            replace(item, value=item.value * reading[1], unit=f"1/{unit}")
            if item.unit == "1/s"
            else item
            for item in result.quantities
        ),
    )


_POWER = "[length]^2 * [mass]^1 * [time]^-3"
_HOURS = {"hour", "day"}


def _kwh_of_givens(intent: PhysicsIntent, result: PhysicsResult) -> PhysicsResult:
    """An energy from a power and a time in hours or days, also in kWh as a bill writes it.

    100 W for 5 hours a day for 30 days is 5.4e7 J (15 kWh): the joules a
    physics class works in, and the kilowatt-hours the meter counts.
    """
    if not any(item.unit == "J" for item in result.quantities):
        return result
    readings = [
        (unit_expression(unit) or "", unit_dimension(unit_expression(unit) or ""))
        for unit in (intent.physics_units or {}).values()
    ]
    has_power = any(reading and reading[0] == _POWER for _, reading in readings)
    in_hours = any(
        reading and reading[0] == _TIME and expression in _HOURS for expression, reading in readings
    )
    if not (has_power and in_hours):
        return result
    target = intent.model_copy(update={"asked_unit": "kWh"})
    converted = _in_the_asked_unit(target, result)
    return replace(
        result,
        quantities=tuple(
            replace(old, detail=f"{plain_number(new.value)} kWh", detail_style="paren")
            if old.unit == "J" and new.unit == "kWh" and old.detail is None
            else old
            for old, new in zip(result.quantities, converted.quantities, strict=True)
        ),
    )


# A long time in seconds also reads in the unit a person counts it in: a 400 km orbit is
# 5545 s (92.4 min), a year 3.16e7 s (365 days). Each unit takes over from twice its size.
_READABLE_TIMES = (
    (2 * 365.25 * 86400, 365.25 * 86400, "years"),
    (2 * 86400, 86400, "days"),
    (2 * 3600, 3600, "h"),
    (120, 60, "min"),
)


def _readable_time(result: PhysicsResult) -> PhysicsResult:
    """A time in seconds of two minutes or more, also shown in min, h, days or years."""
    return replace(
        result,
        quantities=tuple(
            _with_readable_time(item) if item.unit == "s" and item.detail is None else item
            for item in result.quantities
        ),
    )


# A time the solve reached in floating point, read to this share of itself: 7200 s worked
# from 70 km/h and 80 km/h is 7199.999999999999 s, two hours, never "120 min" (STEM round,
# 2026-12-06, lena n128).
_FLOAT_SLACK = 1e-9


def _with_readable_time(item: QuantityResult) -> QuantityResult:
    seconds = abs(item.value) * (1 + _FLOAT_SLACK)
    for at_least, size, unit in _READABLE_TIMES:
        if seconds >= at_least:
            shown = f"{plain_number(item.value / size)} {unit}"
            return replace(item, detail=shown, detail_style="paren")
    return item


def _answers_the_question(intent: PhysicsIntent, result: PhysicsResult) -> bool:
    """Every quantity the question asked for is among the results.

    A solver may answer more (an Atwood pair gives acceleration and tension),
    never something else. A result unit that cannot be read leaves the decision
    to the solver.
    """
    if not intent.asked:
        return True
    produced = [result_dimension(item.unit) for item in result.quantities]
    if not produced or None in produced:
        return True
    return set(intent.asked) <= set(produced)
